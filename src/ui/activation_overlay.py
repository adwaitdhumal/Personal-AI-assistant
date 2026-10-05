"""Siri-Style Ambient Activation Overlay for Windows Desktop.

Provides a soft, highly diffused ambient light field flowing around
the display perimeter using native Win32 Desktop Window Manager (DWM)
32-bit per-pixel alpha compositing (UpdateLayeredWindow).

The center of the display remains strictly 100% transparent and click-through
(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST).
Background applications (Brave browser, VS Code, terminals) retain 100%
keyboard and mouse focus without interruption.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes, c_void_p, c_int, Structure, sizeof, WINFUNCTYPE, c_ssize_t, c_size_t
import math
import queue
import sys
import threading
import time
from typing import Optional, Protocol, runtime_checkable

import numpy as np

from src.config.logging import get_logger
from src.ui.models import OverlayConfig, OverlayVisualState

logger = get_logger("ui.activation_overlay")


@runtime_checkable
class OverlayRendererProtocol(Protocol):
    """Protocol defining the ambient overlay renderer interface."""

    def start(self) -> None:
        """Start the overlay thread and initialize window resources."""
        ...

    def stop(self) -> None:
        """Stop the overlay and release resources."""
        ...

    def set_state(self, state: OverlayVisualState) -> None:
        """Transition the overlay to a new visual state."""
        ...

    @property
    def current_state(self) -> OverlayVisualState:
        """The current active visual animation state."""
        ...

    @property
    def is_visible(self) -> bool:
        """Whether the overlay window is currently rendered and visible."""
        ...


# -----------------------------------------------------------------------------
# Win32 64-bit Compatible Structures & Types
# -----------------------------------------------------------------------------

LRESULT = c_ssize_t
WPARAM = c_size_t
LPARAM = c_ssize_t
WNDPROC = WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)


class WNDCLASSEXW(Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", c_int),
        ("cbWndExtra", c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HANDLE),
    ]


class BITMAPINFOHEADER(Structure):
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


class BITMAPINFO(Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class POINT(Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class BLENDFUNCTION(Structure):
    _fields_ = [
        ("BlendOp", wintypes.BYTE),
        ("BlendFlags", wintypes.BYTE),
        ("SourceConstantAlpha", wintypes.BYTE),
        ("AlphaFormat", wintypes.BYTE),
    ]


# Win32 Constants
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WS_POPUP = 0x80000000

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
SW_SHOW = 5
SW_HIDE = 0
PM_REMOVE = 0x0001
SRCCOPY = 0x00CC0020
HALFTONE = 3


# -----------------------------------------------------------------------------
# Light Field Emitter Model
# -----------------------------------------------------------------------------

class LightFieldEmitter:
    """An independent organic floating light source traveling around the screen perimeter."""

    def __init__(
        self,
        color_rgb: list[float],
        speed: float,
        perim_pos: float,
        sigma_along: float = 140.0,
        sigma_inward: float = 68.0,
        max_alpha: float = 0.98,
        phase: float = 0.0,
    ) -> None:
        self.color = np.array(color_rgb, dtype=np.float32)  # [R, G, B]
        self.speed = speed
        self.perim_pos = perim_pos
        self.sigma_along = sigma_along
        self.sigma_inward = sigma_inward
        self.max_alpha = max_alpha
        self.phase = phase


# -----------------------------------------------------------------------------
# Ambient Activation Overlay Implementation
# -----------------------------------------------------------------------------

class AmbientActivationOverlay:
    """Siri-style diffused ambient light field overlay using Win32 DWM per-pixel alpha."""

    def __init__(self, config: Optional[OverlayConfig] = None) -> None:
        self._config = config or OverlayConfig()
        self._current_state = OverlayVisualState.HIDDEN
        self._target_state = OverlayVisualState.HIDDEN
        self._is_running = False
        self._is_visible = False
        self._is_headless = self._config.headless or (sys.platform != "win32")

        self._cmd_queue: queue.Queue = queue.Queue()
        self._ready_event = threading.Event()
        self._gui_thread: Optional[threading.Thread] = None

        # Display dimensions
        self._screen_w = 1920
        self._screen_h = 1080

        # Downscale computation dimensions for 60+ FPS performance
        self._calc_w = 512
        self._calc_h = 288

        # Origin coordinates (for Phase A button-bloom activation)
        self._origin_x = self._config.origin_x
        self._origin_y = self._config.origin_y

        # Animation timing
        self._anim_start_time = 0.0
        self._state_time = 0.0
        self._activation_progress = 0.0

        # Win32 resources
        self._hwnd = None
        self._hinst = None
        self._wcls_name = "AddySiriAmbientOverlayClass"
        self._wnd_proc_ref = None

        self._hdc_full = None
        self._hbm_full = None
        self._p_full = None

        self._hdc_small = None
        self._hbm_small = None
        self._p_small = None

        # Pre-allocated small frame buffer
        self._small_arr: Optional[np.ndarray] = None
        self._acc_pre: Optional[np.ndarray] = None
        self._acc_a: Optional[np.ndarray] = None
        self._smooth_mask: Optional[np.ndarray] = None

        # Organic emitters
        self._emitters: list[LightFieldEmitter] = []
        self._init_emitters()

    def _init_emitters(self) -> None:
        """Initialize radiant, organic Siri-style multi-color emitters."""
        # Deep Neon Violet (#8A2BE2), Radiant Magenta (#FF0099), Glowing Cyan (#00F0FF),
        # Electric Azure (#1E88E5), Warm Sunset Peach (#FF4081)
        self._emitters = [
            LightFieldEmitter([170, 45, 255], speed=32.0, perim_pos=80.0, phase=0.0),
            LightFieldEmitter([255, 15, 170], speed=42.0, perim_pos=450.0, phase=1.7),
            LightFieldEmitter([0, 245, 255], speed=28.0, perim_pos=900.0, phase=3.1),
            LightFieldEmitter([35, 145, 255], speed=36.0, perim_pos=1250.0, phase=4.6),
            LightFieldEmitter([255, 75, 140], speed=24.0, perim_pos=1500.0, phase=5.8),
        ]

    # -------------------------------------------------------------------------
    # Public Interface
    # -------------------------------------------------------------------------

    @property
    def current_state(self) -> OverlayVisualState:
        return self._current_state

    @property
    def is_visible(self) -> bool:
        return self._is_visible

    def set_origin(self, x: int, y: int) -> None:
        """Set origin coordinates of the button activation bloom."""
        self._origin_x = x
        self._origin_y = y
        if not self._is_headless and self._is_running:
            self._cmd_queue.put(("SET_ORIGIN", (x, y)))

    def activate(self, origin_x: Optional[int] = None, origin_y: Optional[int] = None) -> None:
        """Trigger activation sequence originating at (origin_x, origin_y)."""
        if origin_x is not None and origin_y is not None:
            self._origin_x = origin_x
            self._origin_y = origin_y
        self.set_state(OverlayVisualState.ACTIVATING)

    def deactivate(self) -> None:
        """Smoothly collapse and fade away the ambient light."""
        self.set_state(OverlayVisualState.DEACTIVATING)

    def start(self) -> None:
        """Start the overlay background thread."""
        if self._is_running:
            return

        self._is_running = True
        self._ready_event.clear()

        if self._is_headless:
            self._ready_event.set()
            logger.info("overlay_started_headless")
            return

        self._gui_thread = threading.Thread(
            target=self._run_native_win32_loop,
            name="AddySiriOverlayThread",
            daemon=True,
        )
        self._gui_thread.start()
        self._ready_event.wait(timeout=2.0)
        logger.info("overlay_started", state=self._current_state.value)

    def stop(self) -> None:
        """Stop the overlay and release all resources."""
        if not self._is_running:
            return

        self._is_running = False
        if not self._is_headless and self._gui_thread and self._gui_thread.is_alive():
            self._cmd_queue.put(("STOP", None))
            self._gui_thread.join(timeout=2.0)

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
    # Win32 Native Layered Window Implementation
    # -------------------------------------------------------------------------

    def _run_native_win32_loop(self) -> None:
        """Entry point for native Win32 window message and render loop."""
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            gdi32 = ctypes.windll.gdi32

            # 1. Setup explicit 64-bit argtypes/restypes
            self._setup_win32_signatures(user32, kernel32, gdi32)

            # 2. Get primary monitor dimensions
            self._screen_w = user32.GetSystemMetrics(0)
            self._screen_h = user32.GetSystemMetrics(1)

            # Downscaled render size (~1/3 resolution for high-performance organic diffusion)
            self._calc_w = max(320, self._screen_w // 3)
            self._calc_h = max(180, self._screen_h // 3)

            # Default origin to bottom right if not specified
            if self._origin_x is None:
                self._origin_x = self._screen_w - 80
            if self._origin_y is None:
                self._origin_y = self._screen_h - 80

            # 3. Pre-compute super-ellipse mask on downscaled grid
            self._precompute_mask()

            # 4. Register window class
            self._hinst = kernel32.GetModuleHandleW(None)

            def wnd_proc(hwnd, msg, wparam, lparam):
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wnd_proc_ref = WNDPROC(wnd_proc)

            wcls = WNDCLASSEXW()
            wcls.cbSize = sizeof(WNDCLASSEXW)
            wcls.style = 0
            wcls.lpfnWndProc = self._wnd_proc_ref
            wcls.cbClsExtra = 0
            wcls.cbWndExtra = 0
            wcls.hInstance = self._hinst
            wcls.hIcon = 0
            wcls.hCursor = 0
            wcls.hbrBackground = 0
            wcls.lpszMenuName = None
            wcls.lpszClassName = self._wcls_name
            wcls.hIconSm = 0

            user32.RegisterClassExW(ctypes.byref(wcls))

            # 5. Create fullscreen topmost click-through layered window
            ex_style = (
                WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE
                | WS_EX_TOPMOST
            )
            self._hwnd = user32.CreateWindowExW(
                ex_style,
                self._wcls_name,
                "AddySiriAmbientOverlay",
                WS_POPUP,
                0,
                0,
                self._screen_w,
                self._screen_h,
                0,
                0,
                self._hinst,
                None,
            )

            # 6. Allocate memory DCs and DIB sections
            self._hdc_full, self._hbm_full, self._p_full = self._create_dib(
                self._screen_w, self._screen_h, gdi32, user32
            )
            self._hdc_small, self._hbm_small, self._p_small = self._create_dib(
                self._calc_w, self._calc_h, gdi32, user32
            )

            # Map small DIB to NumPy BGRA array
            buf_s = (ctypes.c_uint8 * (self._calc_w * self._calc_h * 4)).from_address(
                self._p_small.value
            )
            self._small_arr = np.ndarray(
                buffer=buf_s, dtype=np.uint8, shape=(self._calc_h, self._calc_w, 4)
            )

            # Pre-allocated float accumulators
            self._acc_pre = np.zeros((self._calc_h, self._calc_w, 3), dtype=np.float32)
            self._acc_a = np.zeros((self._calc_h, self._calc_w), dtype=np.float32)

            gdi32.SetStretchBltMode(self._hdc_full, HALFTONE)

            self._ready_event.set()

            # 7. Main message pump and animation loop
            self._pump_and_render_loop(user32, gdi32)

        except Exception as exc:
            logger.warning(
                "overlay_native_win32_init_failed_falling_back_to_headless",
                error=str(exc),
            )
            self._is_headless = True
            self._ready_event.set()
        finally:
            self._cleanup_win32()

    def _setup_win32_signatures(self, user32: object, kernel32: object, gdi32: object) -> None:
        """Setup 64-bit safe ctypes function signatures."""
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT

        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            c_int, c_int, c_int, c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND

        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL

        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL

        user32.ShowWindow.argtypes = [wintypes.HWND, c_int]
        user32.ShowWindow.restype = wintypes.BOOL

        user32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
            wintypes.HDC, ctypes.POINTER(POINT), wintypes.COLORREF,
            ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
        ]
        user32.UpdateLayeredWindow.restype = wintypes.BOOL

    def _create_dib(self, w: int, h: int, gdi32: object, user32: object) -> tuple:
        """Create a 32-bit pre-multiplied BGRA top-down DIB section."""
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0

        hdc_screen = user32.GetDC(0)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        p_bits = c_void_p()
        hbm = gdi32.CreateDIBSection(
            hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(p_bits), 0, 0
        )
        gdi32.SelectObject(hdc_mem, hbm)
        user32.ReleaseDC(0, hdc_screen)
        return hdc_mem, hbm, p_bits

    def _precompute_mask(self) -> None:
        """Pre-compute smooth super-ellipse mask on the downscaled grid."""
        W, H = self._calc_w, self._calc_h
        cy, cx = H / 2.0, W / 2.0
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        u = np.abs(x - cx) / cx
        v = np.abs(y - cy) / cy
        p = 4.0
        r_norm = (u**p + v**p) ** (1.0 / p)
        # Smoothstep between 0.65 and 0.95
        t_val = np.clip((r_norm - 0.65) / (0.95 - 0.65), 0.0, 1.0)
        self._smooth_mask = t_val * t_val * (3.0 - 2.0 * t_val)

    def _pump_and_render_loop(self, user32: object, gdi32: object) -> None:
        """Main periodic message pump and high-FPS light field render loop."""
        msg = wintypes.MSG()
        target_interval = 1.0 / max(15, min(60, self._config.target_fps))

        pt_dst = POINT(0, 0)
        size_full = SIZE(self._screen_w, self._screen_h)
        pt_src = POINT(0, 0)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

        hdc_screen = user32.GetDC(0)
        self._anim_start_time = time.perf_counter()

        try:
            while self._is_running:
                loop_start = time.perf_counter()

                # 1. Process Windows Messages
                while user32.PeekMessageW(ctypes.byref(msg), 0, 0, 0, PM_REMOVE):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                # 2. Process Command Queue
                while not self._cmd_queue.empty():
                    try:
                        cmd, arg = self._cmd_queue.get_nowait()
                        if cmd == "STOP":
                            return
                        elif cmd == "SET_STATE":
                            self._handle_state_transition(OverlayVisualState(arg), user32)
                        elif cmd == "SET_ORIGIN":
                            self._origin_x, self._origin_y = arg
                    except Exception as e:
                        logger.error("overlay_cmd_error", error=str(e))

                # 3. Render Animation Frame
                if self._is_visible and self._hwnd:
                    curr_time = time.perf_counter() - self._anim_start_time
                    self._render_light_fields(curr_time)

                    # Hardware upscale via StretchBlt
                    gdi32.StretchBlt(
                        self._hdc_full,
                        0,
                        0,
                        self._screen_w,
                        self._screen_h,
                        self._hdc_small,
                        0,
                        0,
                        self._calc_w,
                        self._calc_h,
                        SRCCOPY,
                    )

                    # DWM Alpha Blit
                    user32.UpdateLayeredWindow(
                        self._hwnd,
                        hdc_screen,
                        ctypes.byref(pt_dst),
                        ctypes.byref(size_full),
                        self._hdc_full,
                        ctypes.byref(pt_src),
                        0,
                        ctypes.byref(blend),
                        ULW_ALPHA,
                    )

                # 4. Pace Framerate
                elapsed = time.perf_counter() - loop_start
                sleep_sec = target_interval - elapsed
                if sleep_sec > 0.001:
                    time.sleep(sleep_sec)

        finally:
            user32.ReleaseDC(0, hdc_screen)

    def _handle_state_transition(self, new_state: OverlayVisualState, user32: object) -> None:
        """Handle state change inside the rendering thread."""
        old_state = self._current_state
        self._current_state = new_state
        self._state_time = time.perf_counter()

        if new_state == OverlayVisualState.HIDDEN:
            self._is_visible = False
            if self._hwnd:
                user32.ShowWindow(self._hwnd, SW_HIDE)
        else:
            if not self._is_visible:
                self._is_visible = True
                if self._hwnd:
                    user32.ShowWindow(self._hwnd, SW_SHOW)

            if new_state == OverlayVisualState.ACTIVATING:
                self._activation_progress = 0.0

        logger.debug(
            "overlay_transitioned",
            old_state=old_state.value,
            new_state=new_state.value,
        )

    def _render_light_fields(self, time_sec: float) -> None:
        """Compute the organic floating 2D Gaussian light fields."""
        if self._small_arr is None or self._acc_pre is None or self._acc_a is None or self._smooth_mask is None:
            return

        W, H = self._calc_w, self._calc_h
        state = self._current_state

        # Clear accumulators
        self._acc_pre.fill(0)
        self._acc_a.fill(0)

        # State parameter modulation
        now = time.perf_counter()
        dt_state = now - self._state_time

        if state == OverlayVisualState.ACTIVATING:
            # 500ms 4-phase activation transition
            self._activation_progress = min(1.0, dt_state / 0.50)
            if self._activation_progress >= 1.0:
                self._current_state = OverlayVisualState.LISTENING
                state = OverlayVisualState.LISTENING
            global_alpha = min(1.0, self._activation_progress * 1.5)
            speed_mult = 1.6

        elif state == OverlayVisualState.LISTENING:
            global_alpha = 0.92
            speed_mult = 1.0

        elif state == OverlayVisualState.PROCESSING:
            global_alpha = 0.98
            speed_mult = 2.4

        elif state == OverlayVisualState.SPEAKING:
            # Speech cadence modulation
            cadence = 0.70 + 0.30 * (
                0.6 * math.sin(time_sec * 8.0) + 0.4 * math.sin(time_sec * 13.0)
            )
            global_alpha = 0.90 * cadence
            speed_mult = 1.3

        elif state == OverlayVisualState.DEACTIVATING:
            deact_p = min(1.0, dt_state / 0.35)
            global_alpha = max(0.0, 1.0 - deact_p)
            speed_mult = 0.4
            if deact_p >= 1.0:
                self._current_state = OverlayVisualState.HIDDEN
                self._is_visible = False
                return

        elif state == OverlayVisualState.ERROR:
            global_alpha = 0.85 * (0.7 + 0.3 * math.sin(time_sec * 3.0))
            speed_mult = 0.6

        else:
            global_alpha = 0.0
            speed_mult = 0.0

        p_total = 2.0 * (W + H)

        # Accumulate organic emitters
        for em in self._emitters:
            pos = (
                em.perim_pos
                + em.speed * speed_mult * time_sec
                + 30.0 * math.sin(time_sec * 0.7 + em.phase)
            ) % p_total

            # Get emitter coordinates
            ex, ey, edge = self._get_emitter_coords(pos, W, H)

            pulse = 0.75 + 0.25 * math.sin(time_sec * 2.2 + em.phase)
            if state == OverlayVisualState.PROCESSING:
                pulse *= 0.85 + 0.15 * math.sin(time_sec * 14.0 + em.phase * 4.0)

            intensity = em.max_alpha * pulse * global_alpha
            if intensity <= 0.01:
                continue

            if edge in ("top", "bottom"):
                sig_x = em.sigma_along
                sig_y = em.sigma_inward * (0.9 + 0.2 * math.sin(time_sec * 1.5 + em.phase))
            else:
                sig_x = em.sigma_inward * (0.9 + 0.2 * math.sin(time_sec * 1.5 + em.phase))
                sig_y = em.sigma_along

            x_min = max(0, int(ex - 2.5 * sig_x))
            x_max = min(W, int(ex + 2.5 * sig_x))
            y_min = max(0, int(ey - 2.5 * sig_y))
            y_max = min(H, int(ey + 2.5 * sig_y))

            if x_max <= x_min or y_max <= y_min:
                continue

            xs = np.arange(x_min, x_max, dtype=np.float32)
            ys = np.arange(y_min, y_max, dtype=np.float32)[:, None]

            gx = np.exp(-((xs - ex) ** 2) / (2.0 * sig_x**2))[None, :]
            gy = np.exp(-((ys - ey) ** 2) / (2.0 * sig_y**2))
            field_a = (gy * gx) * intensity * self._smooth_mask[y_min:y_max, x_min:x_max]

            sub_a = self._acc_a[y_min:y_max, x_min:x_max]
            self._acc_a[y_min:y_max, x_min:x_max] = sub_a + field_a - (sub_a * field_a)

            # In ERROR state, shift color to warm amber/rose
            em_col = em.color if state != OverlayVisualState.ERROR else np.array([255, 60, 60], dtype=np.float32)
            for c in range(3):
                self._acc_pre[y_min:y_max, x_min:x_max, c] += field_a * em_col[c]

        # ---------------------------------------------------------------------
        # Button-Origin Activation Bloom & Wavefront (Phases A, B, C, D)
        # ---------------------------------------------------------------------
        if state == OverlayVisualState.ACTIVATING and self._origin_x is not None and self._origin_y is not None:
            ox = float(self._origin_x) * (float(W) / float(self._screen_w))
            oy = float(self._origin_y) * (float(H) / float(self._screen_h))
            prog = self._activation_progress

            # Phase A: Origin Bloom (prog: 0.0 -> 0.35)
            if prog < 0.40:
                p_b = prog / 0.40
                bloom_r = 15.0 + 25.0 * p_b
                bloom_alpha = min(1.0, p_b * 3.0) * (1.0 - p_b * 0.3)

                x_min = max(0, int(ox - bloom_r * 3.0))
                x_max = min(W, int(ox + bloom_r * 3.0))
                y_min = max(0, int(oy - bloom_r * 3.0))
                y_max = min(H, int(oy + bloom_r * 3.0))

                if x_max > x_min and y_max > y_min:
                    yg, xg = np.mgrid[y_min:y_max, x_min:x_max]
                    d_sq = (xg - ox) ** 2 + (yg - oy) ** 2
                    bloom = np.exp(-d_sq / (2.0 * bloom_r**2)) * bloom_alpha
                    bloom_rgb = np.array([245, 90, 255], dtype=np.float32)

                    sub_a = self._acc_a[y_min:y_max, x_min:x_max]
                    self._acc_a[y_min:y_max, x_min:x_max] = sub_a + bloom - (sub_a * bloom)
                    for c in range(3):
                        self._acc_pre[y_min:y_max, x_min:x_max, c] += bloom * bloom_rgb[c]

            # Phase B & C: Traveling Wavefront (prog: 0.15 -> 0.85)
            if prog >= 0.15:
                p_w = (prog - 0.15) / 0.70
                max_r = math.sqrt(W**2 + H**2) * 0.80
                wave_r = 20.0 + (max_r - 20.0) * p_w
                wave_sig = 35.0
                wave_int = (1.0 - p_w**1.3) * 0.90

                if wave_int > 0.05:
                    x_min = max(0, int(ox - wave_r - wave_sig * 2.5))
                    x_max = min(W, int(ox + wave_r + wave_sig * 2.5))
                    y_min = max(0, int(oy - wave_r - wave_sig * 2.5))
                    y_max = min(H, int(oy + wave_r + wave_sig * 2.5))

                    if x_max > x_min and y_max > y_min:
                        yg, xg = np.mgrid[y_min:y_max, x_min:x_max]
                        d = np.sqrt((xg - ox) ** 2 + (yg - oy) ** 2)
                        wave = np.exp(-((d - wave_r) ** 2) / (2.0 * wave_sig**2)) * wave_int
                        wave_rgb = np.array([90, 210, 255], dtype=np.float32)

                        sub_a = self._acc_a[y_min:y_max, x_min:x_max]
                        self._acc_a[y_min:y_max, x_min:x_max] = sub_a + wave - (sub_a * wave)
                        for c in range(3):
                            self._acc_pre[y_min:y_max, x_min:x_max, c] += wave * wave_rgb[c]

        # Clamp pre-multiplied RGB and Alpha in-place into BGRA DIB memory
        np.clip(self._acc_pre, 0.0, 255.0, out=self._acc_pre)
        self._small_arr[..., 0] = self._acc_pre[..., 2].astype(np.uint8)  # B
        self._small_arr[..., 1] = self._acc_pre[..., 1].astype(np.uint8)  # G
        self._small_arr[..., 2] = self._acc_pre[..., 0].astype(np.uint8)  # R
        self._small_arr[..., 3] = (np.clip(self._acc_a, 0.0, 1.0) * 245.0).astype(np.uint8)  # A

    @staticmethod
    def _get_emitter_coords(s: float, w: int, h: int) -> tuple[float, float, str]:
        """Convert perimeter 1D position s to (x, y) slightly outside screen edges."""
        p = 2.0 * (w + h)
        s = s % p
        if s < w:
            return float(s), -8.0, "top"
        s -= w
        if s < h:
            return float(w + 8.0), float(s), "right"
        s -= h
        if s < w:
            return float(w - s), float(h + 8.0), "bottom"
        s -= h
        return -8.0, float(h - s), "left"

    def _cleanup_win32(self) -> None:
        """Release Win32 GDI objects, DCs, and window handles cleanly."""
        try:
            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32

            if self._hwnd:
                user32.DestroyWindow(self._hwnd)
                self._hwnd = None

            if self._hinst:
                user32.UnregisterClassW(self._wcls_name, self._hinst)
                self._hinst = None

            if self._hbm_full:
                gdi32.DeleteObject(self._hbm_full)
                self._hbm_full = None

            if self._hdc_full:
                gdi32.DeleteDC(self._hdc_full)
                self._hdc_full = None

            if self._hbm_small:
                gdi32.DeleteObject(self._hbm_small)
                self._hbm_small = None

            if self._hdc_small:
                gdi32.DeleteDC(self._hdc_small)
                self._hdc_small = None

        except Exception as exc:
            logger.debug("overlay_win32_cleanup_exception", error=str(exc))
