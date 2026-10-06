"""Theme and visual design constants for the Addy desktop application.

Provides a coherent modern dark color palette, typography definitions,
and styling metrics adhering to Windows desktop conventions.
"""

from __future__ import annotations

# Core Color Palette (Modern Dark Slate & Cyan/Violet Accents)
BG_MAIN = "#121316"         # Deep charcoal canvas
BG_PANEL = "#1a1c23"        # Slightly lighter panel/sidebar background
BG_SURFACE = "#222530"      # Card/bubble surface background
BG_SURFACE_HOVER = "#2a2e3d"# Hover state for interactive surface cards
BG_INPUT = "#16181f"        # Text entry box background
BG_BORDER = "#2e3240"       # Subtle divider/border line

# Accent & Brand Colors
ACCENT_PRIMARY = "#00d2ff"  # Neon Cyan / Electric Blue (Addy brand color)
ACCENT_SECONDARY = "#9b51e0"# Electric Purple / Violet
ACCENT_MUTED = "#0088a8"    # Subdued cyan for borders/focus
ACCENT_FOCUS = "#00f0ff"    # Highlighting / glow focus

# Text & Foreground Colors
TEXT_PRIMARY = "#f0f2f5"    # High contrast primary text
TEXT_SECONDARY = "#a0a6b5"  # Muted secondary text
TEXT_MUTED = "#656c7d"      # Dim / placeholder text
TEXT_INVERSE = "#0c0d10"    # Black text on bright backgrounds

# Status Indicators
STATUS_IDLE = "#656c7d"       # Muted slate
STATUS_LISTENING = "#00d2ff"  # Electric cyan
STATUS_PROCESSING = "#9b51e0" # Purple wave
STATUS_SPEAKING = "#7928ca"   # Vibrant violet
STATUS_SUCCESS = "#34c759"    # iOS/Windows green
STATUS_WARNING = "#ff9f0a"    # Amber warning
STATUS_ERROR = "#ff3b30"      # Bright red error

# Chat Bubble Colors
BUBBLE_USER = "#2a3b5c"       # Deep slate blue for user turns
BUBBLE_USER_TEXT = "#ffffff"  # Crisp white text
BUBBLE_ASSISTANT = "#1f222c"  # Dark neutral surface for Addy
BUBBLE_ASSISTANT_TEXT = "#f0f2f5"

# Typography
FONT_FAMILY = "Segoe UI"
FONT_CODE = "Consolas"

FONT_HEADER = (FONT_FAMILY, 14, "bold")
FONT_TITLE = (FONT_FAMILY, 11, "bold")
FONT_BODY = (FONT_FAMILY, 10, "normal")
FONT_BODY_BOLD = (FONT_FAMILY, 10, "bold")
FONT_CAPTION = (FONT_FAMILY, 9, "normal")
FONT_SMALL = (FONT_FAMILY, 8, "normal")
FONT_MONO = (FONT_CODE, 9, "normal")

# Layout & Dimensions
WINDOW_MIN_WIDTH = 420
WINDOW_MIN_HEIGHT = 580
WINDOW_DEFAULT_WIDTH = 480
WINDOW_DEFAULT_HEIGHT = 700

CORNER_RADIUS = 8
PADDING_SMALL = 6
PADDING_MEDIUM = 12
PADDING_LARGE = 18

