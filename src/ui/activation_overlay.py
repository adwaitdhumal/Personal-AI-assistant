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
# Organic Light Cloud Model
# -----------------------------------------------------------------------------

class OrganicLightCloud:
    """An independent organic floating 2D Gaussian light source hovering near the perimeter."""

    def __init__(
        self,
        color_rgb: list[float],
        init_s: float,
        speed: float,
        sig_parallel: float = 92.0,
        sig_perp: float = 38.0,
        base_alpha: float = 0.88,
        phase: float = 0.0,
    ) -> None:
        self.color = np.array(color_rgb, dtype=np.float32)  # [R, G, B]
        self.init_s = init_s
        self.speed = speed
        self.sig_parallel = sig_parallel
        self.sig_perp = sig_perp
        self.base_alpha = base_alpha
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

        # Inward track distance and corner radius
        self._d_inward = 42.0
        self._r_corner = 50.0

        # Track parameters
        self._len_top = 0.0
        self._len_right = 0.0
        self._len_corner = 0.0
        self._total_track = 0.0
        self._x_min = 0.0
        self._x_max = 0.0
        self._y_min = 0.0
        self._y_max = 0.0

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

        # Pre-allocated small frame buffer & grids
        self._small_arr: Optional[np.ndarray] = None
        self._acc_pre: Optional[np.ndarray] = None
        self._acc_a: Optional[np.ndarray] = None
        self._center_mask: Optional[np.ndarray] = None
        self._x_grid: Optional[np.ndarray] = None
        self._y_grid: Optional[np.ndarray] = None

        # Organic clouds
        self._clouds: list[OrganicLightCloud] = []
        self._init_clouds()

    def _init_clouds(self) -> None:
        """Initialize radiant, organic Siri-style multi-color emitters with wide dark spacing."""
        # Cloud 0: Radiant Magenta / Pink ([255, 30, 160])
        # Cloud 1: Electric Cyan / Aqua ([0, 235, 240])
        # Cloud 2: Deep Neon Violet ([150, 45, 255])
        # Cloud 3: Luminous Electric Blue ([40, 135, 255])
        self._clouds = [
            OrganicLightCloud([255, 30, 160], init_s=80.0, speed=21.0, sig_parallel=95.0, sig_perp=38.0, base_alpha=0.88, phase=0.0),
            OrganicLightCloud([0, 235, 240], init_s=420.0, speed=16.0, sig_parallel=88.0, sig_perp=36.0, base_alpha=0.90, phase=1.7),
            OrganicLightCloud([150, 45, 255], init_s=720.0, speed=24.0, sig_parallel=92.0, sig_perp=40.0, base_alpha=0.86, phase=3.2),
            OrganicLightCloud([40, 135, 255], init_s=980.0, speed=18.0, sig_parallel=86.0, sig_perp=35.0, base_alpha=0.84, phase=4.8),
        ]

    def _init_track_geometry(self) -> None:
        """Compute smooth rounded perimeter track geometry."""
        W, H = self._calc_w, self._calc_h
        d = self._d_inward
        r = self._r_corner

        self._x_min = d + r
        self._x_max = W - d - r
        self._y_min = d + r
        self._y_max = H - d - r

        self._len_top = self._x_max - self._x_min
        self._len_corner = 0.5 * math.pi * r
        self._len_right = self._y_max - self._y_min
        self._total_track = 2.0 * self._len_top + 2.0 * self._len_right + 4.0 * self._len_corner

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
            self._calc_w = 512
            self._calc_h = 288
            self._init_track_geometry()

            # Default origin to bottom right if not specified
            if self._origin_x is None:
                self._origin_x = self._screen_w - 90
            if self._origin_y is None:
                self._origin_y = self._screen_h - 90

            # 3. Pre-compute coordinate grids and center mask
            self._precompute_grids_and_mask()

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

    def _precompute_grids_and_mask(self) -> None:
        """Pre-compute coordinate grids and smooth super-ellipse center cutout."""
        W, H = self._calc_w, self._calc_h
        self._y_grid, self._x_grid = np.mgrid[0:H, 0:W].astype(np.float32)

        cx, cy = W / 2.0, H / 2.0
        u = np.abs(self._x_grid - cx) / cx
        v = np.abs(self._y_grid - cy) / cy
        p = 4.0
        r_norm = (u**p + v**p) ** (1.0 / p)
        # Smoothstep between 0.62 and 0.92
        t_val = np.clip((r_norm - 0.62) / (0.92 - 0.62), 0.0, 1.0)
        self._center_mask = t_val * t_val * (3.0 - 2.0 * t_val)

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

    def _get_track_point_and_tangent(self, s: float) -> tuple[float, float, float, float]:
        """Compute (x, y) and unit tangent (tx, ty) along the smooth rounded perimeter track."""
        if self._total_track <= 0:
            return 40.0, 40.0, 1.0, 0.0

        s = s % self._total_track
        # 1. Top straight
        if s < self._len_top:
            return self._x_min + s, self._d_inward, 1.0, 0.0
        s -= self._len_top

        # 2. Top-right corner arc
        if s < self._len_corner:
            theta = (s / self._len_corner) * (0.5 * math.pi)
            return (
                self._x_max + self._r_corner * math.sin(theta),
                self._y_min - self._r_corner * math.cos(theta),
                math.cos(theta),
                math.sin(theta),
            )
        s -= self._len_corner

        # 3. Right straight
        if s < self._len_right:
            return self._calc_w - self._d_inward, self._y_min + s, 0.0, 1.0
        s -= self._len_right

        # 4. Bottom-right corner arc
        if s < self._len_corner:
            theta = (s / self._len_corner) * (0.5 * math.pi)
            return (
                self._x_max + self._r_corner * math.cos(theta),
                self._y_max + self._r_corner * math.sin(theta),
                -math.sin(theta),
                math.cos(theta),
            )
        s -= self._len_corner

        # 5. Bottom straight
        if s < self._len_top:
            return self._x_max - s, self._calc_h - self._d_inward, -1.0, 0.0
        s -= self._len_top

        # 6. Bottom-left corner arc
        if s < self._len_corner:
            theta = (s / self._len_corner) * (0.5 * math.pi)
            return (
                self._x_min - self._r_corner * math.sin(theta),
                self._y_max + self._r_corner * math.sin(theta),
                -math.cos(theta),
                -math.sin(theta),
            )
        s -= self._len_corner

        # 7. Left straight
        if s < self._len_right:
            return self._d_inward, self._y_max - s, 0.0, -1.0
        s -= self._len_right

        # 8. Top-left corner arc
        theta = (s / self._len_corner) * (0.5 * math.pi)
        return (
            self._x_min - self._r_corner * math.cos(theta),
            self._y_min - self._r_corner * math.sin(theta),
            math.sin(theta),
            -math.cos(theta),
        )

    def _render_light_fields(self, time_sec: float) -> None:
        """Compute the organic floating 2D Gaussian light fields."""
        if (
            self._small_arr is None
            or self._acc_pre is None
            or self._acc_a is None
            or self._center_mask is None
            or self._x_grid is None
            or self._y_grid is None
        ):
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
            global_alpha = 0.85
            speed_mult = 1.0

        elif state == OverlayVisualState.PROCESSING:
            global_alpha = 0.95
            speed_mult = 2.2

        elif state == OverlayVisualState.SPEAKING:
            global_alpha = 0.88
            speed_mult = 1.2

        elif state == OverlayVisualState.DEACTIVATING:
            deact_p = min(1.0, dt_state / 0.35)
            global_alpha = max(0.0, 1.0 - deact_p)
            speed_mult = 0.4
            if deact_p >= 1.0:
                self._current_state = OverlayVisualState.HIDDEN
                self._is_visible = False
                return

        elif state == OverlayVisualState.ERROR:
            global_alpha = 0.88
            speed_mult = 0.7

        else:
            global_alpha = 0.0
            speed_mult = 0.0

        # Accumulate organic 2D Gaussian clouds
        for k, cl in enumerate(self._clouds):
            s_pos = (
                cl.init_s
                + cl.speed * speed_mult * time_sec
                + 22.0 * math.sin(time_sec * 0.5 + cl.phase)
            ) % self._total_track
            x0, y0, tx, ty = self._get_track_point_and_tangent(s_pos)

            # Compute dynamic sig_x and sig_y based on track orientation
            sig_x = cl.sig_perp + (cl.sig_parallel - cl.sig_perp) * abs(tx)
            sig_y = cl.sig_perp + (cl.sig_parallel - cl.sig_perp) * abs(ty)

            # Pulse / modulation per state
            if state == OverlayVisualState.LISTENING:
                pulse = 0.65 + 0.35 * math.sin(time_sec * 1.8 + cl.phase)
            elif state == OverlayVisualState.PROCESSING:
                pulse = 0.70 + 0.30 * math.sin(time_sec * 12.0 + cl.phase * 3.0)
            elif state == OverlayVisualState.SPEAKING:
                # Asynchronous speech cadence per cloud: different clouds pulse out of sync
                pulse = 0.45 + 0.40 * math.sin(time_sec * 7.5 + cl.phase) * math.cos(time_sec * 13.0 + 2.0 * cl.phase)
            elif state == OverlayVisualState.ERROR:
                pulse = 0.70 + 0.30 * math.sin(time_sec * 2.8 + cl.phase)
            else:
                pulse = 0.8

            intensity = cl.base_alpha * pulse * global_alpha
            if intensity <= 0.01:
                continue

            d_sq = ((self._x_grid - x0) ** 2) / (2.0 * sig_x**2) + ((self._y_grid - y0) ** 2) / (2.0 * sig_y**2)
            g2d = np.exp(-d_sq) * intensity * self._center_mask

            # In error state, shift palette to crimson, amber, coral per cloud
            if state == OverlayVisualState.ERROR:
                err_pal = [
                    [255, 45, 65],
                    [255, 125, 35],
                    [225, 35, 95],
                    [255, 85, 45],
                ]
                col = np.array(err_pal[k % len(err_pal)], dtype=np.float32)
            else:
                col = cl.color

            self._acc_a = self._acc_a + g2d - (self._acc_a * g2d)
            for c in range(3):
                self._acc_pre[..., c] += g2d * col[c]

        # ---------------------------------------------------------------------
        # Button-Origin Activation Bloom & Wavefront (Phases A, B, C, D)
        # ---------------------------------------------------------------------
        if state == OverlayVisualState.ACTIVATING and self._origin_x is not None and self._origin_y is not None:
            ox = float(self._origin_x) * (float(W) / float(self._screen_w))
            oy = float(self._origin_y) * (float(H) / float(self._screen_h))
            prog = self._activation_progress

            # Phase A: Origin Bloom (prog: 0.0 -> 0.35)
            if prog < 0.35:
                p_b = prog / 0.35
                bloom_r = 14.0 + 20.0 * p_b
                d_sq = (self._x_grid - ox) ** 2 + (self._y_grid - oy) ** 2
                bloom = np.exp(-d_sq / (2.0 * bloom_r**2)) * min(1.0, p_b * 3.0)
                bloom_col = np.array([245, 80, 255], dtype=np.float32)
                self._acc_a = self._acc_a + bloom - (self._acc_a * bloom)
                for c in range(3):
                    self._acc_pre[..., c] += bloom * bloom_col[c]

            # Phase B & C: Traveling Wavefront (prog: 0.20 -> 0.85)
            elif prog >= 0.20:
                p_w = (prog - 0.20) / 0.70
                max_r = math.sqrt(W**2 + H**2) * 0.75
                wave_r = 18.0 + (max_r - 18.0) * p_w
                d = np.sqrt((self._x_grid - ox) ** 2 + (self._y_grid - oy) ** 2)
                sig_w = 26.0
                wave = np.exp(-((d - wave_r) ** 2) / (2.0 * sig_w**2)) * (1.0 - p_w**1.2) * 0.85
                wave_col = np.array([70, 215, 255], dtype=np.float32)
                self._acc_a = self._acc_a + wave - (self._acc_a * wave)
                for c in range(3):
                    self._acc_pre[..., c] += wave * wave_col[c]

        # Clamp pre-multiplied RGB and Alpha in-place into BGRA DIB memory
        np.clip(self._acc_pre, 0.0, 255.0, out=self._acc_pre)
        self._small_arr[..., 0] = self._acc_pre[..., 2].astype(np.uint8)  # B
        self._small_arr[..., 1] = self._acc_pre[..., 1].astype(np.uint8)  # G
        self._small_arr[..., 2] = self._acc_pre[..., 0].astype(np.uint8)  # R
        self._small_arr[..., 3] = (np.clip(self._acc_a, 0.0, 1.0) * 230.0).astype(np.uint8)  # A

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
