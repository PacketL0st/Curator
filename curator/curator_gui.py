"""Tkinter front-end for Curator.

The console app (curator.py) stays fully functional as the fallback:
this file only adds a window on top of the same engine functions.
"""

from __future__ import annotations

from collections import deque
import copy
import io
import json
import math
import os
import queue
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

# pythonw gives us no stdout/stderr at all; the engine prints during normal use,
# so give it a file instead of letting AttributeError kill the window.
_LOG = Path(__file__).resolve().parent / "snapshots" / "gui.log"
LOG_MAX_BYTES = 256 * 1024       # gui.log is wiped on launch once it has grown past this


def _cap_log(path: Path, limit: int = LOG_MAX_BYTES) -> None:
    """Start a launch with a clean gui.log once the old one has grown past `limit`."""
    try:
        if path.exists() and path.stat().st_size > limit:
            path.unlink()
    except OSError:
        pass


_LOG.parent.mkdir(parents=True, exist_ok=True)
if sys.stdout is None or sys.stderr is None:
    _cap_log(_LOG)
    _stream = open(_LOG, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _stream
    sys.stderr = sys.stderr or _stream

import tkinter as tk  # noqa: E402
from tkinter import font as tkfont  # noqa: E402
from tkinter import messagebox  # noqa: E402

import curator as sc  # noqa: E402
import setup_wizard  # noqa: E402



def wake_say(sep: str = " or ") -> str:
    """The configured activation phrases as a quoted list for messages.

    Reads sc.wake_phrases() on every call, so Settings -> Activation Phrases is
    reflected at once: defaults give "'system command' or 'hey spotify'".
    """
    return sep.join(f"'{phrase}'" for phrase in sc.wake_phrases())


def wake_tooltip() -> str:
    """The Mic button's hover text, naming the phrases in force right now."""
    return ("Voice activation on/off - lit means hands-free listening "
            f"for {wake_say()}; amber is push-to-talk only")


# ------------------------------------------------------------------ themes
#: Six built-in palettes (the approved overhaul mockups). Each carries the
#: solid panel colours Tk widgets need (Tk cannot do transparency) plus the
#: glow colours the rendered window backdrop uses. Velvet Silk is the purple
#: preset; Mono Contrast is the high-contrast accessibility preset.
PRESETS = {
    "nebula": {
        "name": "Nebula Glass",
        "bg": "#07060F", "panel": "#15122B", "panel2": "#221C3E",
        "header_bg": "#0B0918", "log_bg": "#0C0A1B", "entry_bg": "#14112E",
        "text": "#F6F3FF", "muted": "#BAB2DC",
        "accent": "#22D3EE", "accent2": "#F472B6",
        "ok": "#34D399", "err": "#FB7185", "warn": "#FBBF24", "dot": "#FF2D55",
        "backdrop_accents": ["#8B5CF6", "#EC4899", "#22D3EE"],
        "bg_style": "nebula",
    },
    "velvet": {
        "name": "Velvet Silk",
        "bg": "#0B0614", "panel": "#1B0F2E", "panel2": "#2A1A44",
        "header_bg": "#0D0717", "log_bg": "#100818", "entry_bg": "#1D1036",
        "text": "#F9F5FF", "muted": "#C3B2DE",
        "accent": "#C084FC", "accent2": "#F0ABFC",
        "ok": "#5EEAD4", "err": "#FB7185", "warn": "#FBBF24", "dot": "#FF2D55",
        "backdrop_accents": ["#7C3AED", "#C026D3", "#F0ABFC"],
        "bg_style": "silk",
    },
    "aurora": {
        "name": "Aurora Drift",
        "bg": "#041014", "panel": "#0B1E24", "panel2": "#13303A",
        "header_bg": "#061217", "log_bg": "#061217", "entry_bg": "#0C222A",
        "text": "#EFFDFB", "muted": "#9FC6C6",
        "accent": "#2DD4BF", "accent2": "#A78BFA",
        "ok": "#34D399", "err": "#FB7185", "warn": "#FBBF24", "dot": "#FF3B5C",
        "backdrop_accents": ["#34D399", "#2DD4BF", "#A78BFA"],
        "bg_style": "aurora",
    },
    "solar": {
        "name": "Solar Bloom",
        "bg": "#150B08", "panel": "#25150F", "panel2": "#3A251B",
        "header_bg": "#120906", "log_bg": "#150C08", "entry_bg": "#2B1810",
        "text": "#FFF7ED", "muted": "#D8B7A6",
        "accent": "#FDBA74", "accent2": "#FB7185",
        "ok": "#86EFAC", "err": "#FCA5A5", "warn": "#FDE047", "dot": "#FF3B30",
        "backdrop_accents": ["#FB7185", "#FB923C", "#FACC15"],
        "bg_style": "bloom",
    },
    "ocean": {
        "name": "Ocean Tide",
        "bg": "#04101F", "panel": "#0C2138", "panel2": "#163453",
        "header_bg": "#061322", "log_bg": "#061322", "entry_bg": "#0E2642",
        "text": "#F0F9FF", "muted": "#A2BAD8",
        "accent": "#38BDF8", "accent2": "#5EEAD4",
        "ok": "#34D399", "err": "#FB7185", "warn": "#FCD34D", "dot": "#FF2D55",
        "backdrop_accents": ["#38BDF8", "#3B82F6", "#2DD4BF"],
        "bg_style": "waves",
    },
    "mono": {
        "name": "Mono Contrast",
        "bg": "#000000", "panel": "#0C0C0C", "panel2": "#1B1B1B",
        "header_bg": "#000000", "log_bg": "#070707", "entry_bg": "#0C0C0C",
        "text": "#FFFFFF", "muted": "#D0D0D0",
        "accent": "#FFD60A", "accent2": "#FFFFFF",
        "ok": "#5EF2C0", "err": "#FF8A9A", "warn": "#FFD60A", "dot": "#FF453A",
        "backdrop_accents": ["#FFFFFF", "#FFD60A", "#FFFFFF"],
        "bg_style": "mono",
    },
}
PRESET_ORDER = ("nebula", "velvet", "aurora", "solar", "ocean", "mono")
#: Human names for the colour slots shown on the Theme tab swatches.
COLOUR_LABELS = {
    "bg": "Background", "panel": "Panel", "panel2": "Panel 2", "header_bg": "Header",
    "log_bg": "Log", "entry_bg": "Input", "text": "Text", "muted": "Muted Text",
    "accent": "Accent", "accent2": "Accent 2", "ok": "Success", "err": "Error",
    "warn": "Warning", "dot": "Mic Dot",
}
PALETTE_KEYS = ("bg", "panel", "panel2", "header_bg", "log_bg", "entry_bg", "text",
                "muted", "accent", "accent2", "ok", "err", "warn", "dot",
                "backdrop_accents")
BG_STYLES = ("silk", "aurora", "bloom", "waves", "nebula", "gradient")
POSITIONS = ("center", "top-left", "top-right", "bottom-left", "bottom-right", "last")
CLOCK_SIZES = ("small", "medium", "large")
MOTION_MODES = ("off", "subtle", "full")
TEXT_SCALES = (100, 115, 130, 150)
LOG_ROW_CHOICES = (5, 10, 99)
#: Appearance editor tabs (label shown on the tab button) and the keys each
#: tab owns - Reset tab restores exactly these from DEFAULTS.
EDITOR_TABS = (("theme", "Theme"), ("background", "Background"), ("player", "Player"),
               ("general", "General"), ("access", "Access"))
EDITOR_TAB_KEYS = {
    "theme": ("preset",) + PALETTE_KEYS,
    "background": ("bg_style", "palette_source", "custom_hue", "glass_opacity",
                   "backdrop_dim", "backdrop_blur", "grain", "brightness", "saturation",
                   "contrast", "vignette", "pattern_size", "pattern_direction",
                   "particles", "motion", "custom_bg"),
    "player": ("window", "position", "last_x", "last_y", "always_on_top", "vinyl",
               "art_size"),
    "general": ("show_clock", "show_date", "clock_size", "motion_fps"),
    "access": ("text_scale", "reduced_motion", "larger_buttons", "strong_focus",
               "cb_safe", "extended_tooltips", "log_rows"),
}
CB_SAFE_COLOURS = {"ok": "#56B4E9", "err": "#E69F00", "warn": "#F0E442"}

#: Every appearance key with its default. Preset palettes seed the first 16.
DEFAULTS = {
    "preset": "nebula",
    **{k: (list(v) if isinstance(v, list) else v) for k, v in PRESETS["nebula"].items()
       if k != "name"},
    # --- background
    "palette_source": "album",      # album | preset | custom
    "custom_hue": 265,              # 0-360, used when palette_source == custom
    "glass_opacity": 78,            # %
    "backdrop_dim": 35,             # %
    "backdrop_blur": 18,            # px
    "grain": 6,                     # %
    "brightness": 100,              # %
    "saturation": 100,              # %
    "contrast": 100,                # %
    "vignette": 25,                 # %
    "pattern_size": 100,            # %
    "pattern_direction": "normal",  # normal | reverse
    "particles": 35,                # 0-100
    "motion": "subtle",             # off | subtle | full
    "motion_fps": 15,               # 10 / 15 / 30
    "custom_bg": "",                # path to a background picture
    # --- player
    "art_size": 76,
    "window": "600x360",
    "position": "center",
    "last_x": -1,
    "last_y": -1,
    "always_on_top": False,
    "vinyl": False,
    "font_size": 10,
    # --- clock callout
    "show_clock": True,
    "show_date": True,
    "clock_size": "small",
    # --- accessibility
    "text_scale": 100,
    "reduced_motion": False,
    "larger_buttons": False,
    "strong_focus": True,
    "cb_safe": False,
    "extended_tooltips": True,
    "log_rows": 5,
}

APPEARANCE = Path(__file__).resolve().parent / "appearance.json"

BG = DEFAULTS["bg"]
PANEL = DEFAULTS["panel"]
PANEL2 = DEFAULTS["panel2"]
FG = DEFAULTS["text"]
MUTED = DEFAULTS["muted"]
ACCENT = DEFAULTS["accent"]
ACCENT2 = DEFAULTS["accent2"]
OK = DEFAULTS["ok"]
ERR = DEFAULTS["err"]
WARN = DEFAULTS["warn"]
DOT = DEFAULTS["dot"]
HEADER_BG = DEFAULTS["header_bg"]
LOG_BG = DEFAULTS["log_bg"]
ENTRY_BG = DEFAULTS["entry_bg"]
ART_SIZE = DEFAULTS["art_size"]
WINDOW = DEFAULTS["window"]
FONT_SIZE = DEFAULTS["font_size"]
TEXT_SCALE = 100.0
LARGER_BUTTONS = False
STRONG_FOCUS = True
EXTENDED_TOOLTIPS = True
LOG_ROWS = 5


def _clamp(value, low, high, default):
    """Clamp a hand-edited JSON value; anything unusable falls back to `default`."""
    try:
        if isinstance(default, bool):
            return bool(value)
        if isinstance(default, int):
            return max(int(low), min(int(high), int(float(value))))
        return max(float(low), min(float(high), float(value)))
    except (TypeError, ValueError):
        return default


def _clean_colour(value, fallback):
    """'#rrggbb' or the fallback (a bad colour in JSON must never crash Tk)."""
    text = str(value or "").strip()
    if len(text) == 7 and text.startswith("#"):
        try:
            int(text[1:], 16)
            return text.lower()
        except ValueError:
            pass
    return fallback


def load_appearance() -> dict:
    """Read appearance.json, merge it over the defaults and set the theme globals.

    A file written before the Theme overhaul (no "preset" key) is ignored in
    favour of the new Nebula Glass defaults, so the upgrade shows the approved
    look instead of half-old colours. Every value is validated: hand-edited JSON
    can never crash the window.
    """
    data = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    stored: dict = {}
    try:
        raw = json.loads(APPEARANCE.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict) and "preset" in raw:
            stored = raw
    except (OSError, json.JSONDecodeError):
        stored = {}
    for key in DEFAULTS:
        if key in stored:
            data[key] = stored[key]
    preset_key = str(stored.get("preset") or "nebula")
    if preset_key not in PRESETS:
        preset_key = "nebula"
    preset = PRESETS[preset_key]
    data["preset"] = preset_key
    # fill any palette key that a hand-edited file omitted, from its preset
    for key in PALETTE_KEYS:
        if key not in stored or (key != "backdrop_accents" and not isinstance(data.get(key), str)):
            data[key] = list(preset[key]) if isinstance(preset[key], list) else preset[key]
        elif key != "backdrop_accents":
            data[key] = _clean_colour(data[key], preset[key])
    if not isinstance(data.get("backdrop_accents"), list) or len(data["backdrop_accents"]) < 3:
        data["backdrop_accents"] = list(preset["backdrop_accents"])

    # --- validated enums and numbers (never trust a hand-edited file)
    if data.get("bg_style") not in BG_STYLES + ("mono",):
        data["bg_style"] = preset.get("bg_style", "nebula")
    if data.get("palette_source") not in ("album", "preset", "custom"):
        data["palette_source"] = "album"
    if data.get("pattern_direction") not in ("normal", "reverse"):
        data["pattern_direction"] = "normal"
    if data.get("motion") not in MOTION_MODES:
        data["motion"] = "subtle"
    if data.get("position") not in POSITIONS:
        data["position"] = "center"
    if data.get("clock_size") not in CLOCK_SIZES:
        data["clock_size"] = "small"
    data["custom_hue"] = _clamp(data.get("custom_hue"), 0, 360, 265)
    data["glass_opacity"] = _clamp(data.get("glass_opacity"), 20, 100, 78)
    data["backdrop_dim"] = _clamp(data.get("backdrop_dim"), 0, 85, 35)
    data["backdrop_blur"] = _clamp(data.get("backdrop_blur"), 0, 40, 18)
    data["grain"] = _clamp(data.get("grain"), 0, 30, 6)
    data["brightness"] = _clamp(data.get("brightness"), 40, 160, 100)
    data["saturation"] = _clamp(data.get("saturation"), 0, 200, 100)
    data["contrast"] = _clamp(data.get("contrast"), 40, 160, 100)
    data["vignette"] = _clamp(data.get("vignette"), 0, 100, 25)
    data["pattern_size"] = _clamp(data.get("pattern_size"), 40, 200, 100)
    data["particles"] = _clamp(data.get("particles"), 0, 100, 35)
    data["motion_fps"] = _clamp(data.get("motion_fps"), 5, 30, 15)
    data["art_size"] = _clamp(data.get("art_size"), 32, 160, 76)
    data["font_size"] = _clamp(data.get("font_size"), 8, 18, 10)
    data["last_x"] = _clamp(data.get("last_x"), -100000, 100000, -1)
    data["last_y"] = _clamp(data.get("last_y"), -100000, 100000, -1)
    try:
        scale = int(round(float(data.get("text_scale", 100))))
    except (TypeError, ValueError):
        scale = 100
    data["text_scale"] = min(TEXT_SCALES, key=lambda option: abs(option - scale))
    try:
        rows = int(data.get("log_rows", 5))
    except (TypeError, ValueError):
        rows = 5
    data["log_rows"] = rows if rows in LOG_ROW_CHOICES else 5
    for key in ("always_on_top", "vinyl", "show_clock", "show_date", "reduced_motion",
                "larger_buttons", "strong_focus", "cb_safe", "extended_tooltips"):
        data[key] = bool(data.get(key))
    data["window"], _clamped = fit_geometry(str(data.get("window") or DEFAULTS["window"]))

    # --- derived colours: glass opacity lightens the solid panels toward the backdrop
    apply_theme_globals(data)
    return data


def apply_theme_globals(data: dict) -> None:
    """Set the module's theme globals from a validated appearance dict.

    Split out of load_appearance() so the editor's live Preview can paint the
    window with the pending copy WITHOUT writing appearance.json - Apply is still
    the only thing that saves.
    """
    global BG, PANEL, PANEL2, FG, MUTED, ACCENT, ACCENT2, OK, ERR, WARN, DOT
    global HEADER_BG, LOG_BG, ENTRY_BG
    global ART_SIZE, WINDOW, FONT_SIZE
    global TEXT_SCALE, LARGER_BUTTONS, STRONG_FOCUS, EXTENDED_TOOLTIPS, LOG_ROWS
    BG = data["bg"]
    # blend(fg, bg, t): t=0 gives bg. 14% accent mixed into the window background.
    tint = blend(data["accent"], data["bg"], 0.14)
    fade = max(0.0, min(0.60, (100.0 - float(data["glass_opacity"])) / 100.0 * 0.55))
    PANEL = blend(tint, data["panel"], fade)      # fade 1 -> panel, 0 -> tint
    HEADER_BG = data["header_bg"]
    LOG_BG = blend(tint, data["log_bg"], fade)
    ENTRY_BG = blend(tint, data["entry_bg"], fade)
    PANEL2 = data["panel2"]
    FG, MUTED = data["text"], data["muted"]
    ACCENT, ACCENT2 = data["accent"], data["accent2"]
    OK, ERR, WARN = data["ok"], data["err"], data["warn"]
    if data["cb_safe"]:
        OK, ERR, WARN = CB_SAFE_COLOURS["ok"], CB_SAFE_COLOURS["err"], CB_SAFE_COLOURS["warn"]
    DOT = data["dot"]
    ART_SIZE = int(data["art_size"])
    WINDOW = str(data["window"])
    FONT_SIZE = int(data["font_size"])
    TEXT_SCALE = float(data["text_scale"])
    LARGER_BUTTONS = bool(data["larger_buttons"])
    STRONG_FOCUS = bool(data["strong_focus"])
    EXTENDED_TOOLTIPS = bool(data["extended_tooltips"])
    LOG_ROWS = int(data["log_rows"])


def preset_backdrop(theme: dict, key: str) -> None:
    """Copy one built-in preset's palette + default style into `theme` (in place)."""
    preset = PRESETS.get(str(key))
    if not preset:
        return
    theme["preset"] = str(key)
    for name in PALETTE_KEYS:
        theme[name] = list(preset[name]) if isinstance(preset[name], list) else preset[name]
    theme["bg_style"] = preset["bg_style"]


def fs(size: float, *style) -> tuple:
    """A Tk font tuple whose size follows the Text scale accessibility setting."""
    return ("Segoe UI", max(7, int(round(size * TEXT_SCALE / 100.0))), *style)


def format_clock(now=None) -> "tuple[str, str]":
    """Local 12-hour time with no leading zero + M/D/YY date from the Windows clock.

    Examples: 6:10 PM and 12/29/26. `now` defaults to datetime.now(), i.e. the
    current local time (the same time zone Windows is set to).
    """
    if now is None:
        import datetime  # noqa: PLC0415 - only needed when the clock ticks
        now = datetime.datetime.now()
    hour = now.hour % 12 or 12
    suffix = "AM" if now.hour < 12 else "PM"
    return f"{hour}:{now.minute:02d} {suffix}", f"{now.month}/{now.day}/{now.year % 100:02d}"



def best_art(images: list, target: int) -> "str | None":
    """Smallest Spotify cover that still covers `target` px (avoids upscaling a 64px thumb)."""
    cover = None
    for image in images:
        width = int(image.get("width") or 0)
        if width >= target and (cover is None or width < int(cover.get("width") or 0)):
            cover = image
    chosen = cover or (images[0] if images else {})
    return chosen.get("url")


MIN_W, MIN_H = 460, 200          # smallest window that still lays out cleanly (the
                                 # full toolbar row needs 455 px since shuffle + repeat)
# Polling is adaptive to protect the Spotify quota: a command, a track change or
# the launch itself opens a fast window, then the poller settles to POLL_SLOW.
POLL_PLAYING = 0.8               # seconds between /me/player polls while playing, fast window
POLL_PAUSED = 2.0                # ...while paused, fast window
POLL_SLOW = 2.5                  # visible + playing, once the fast window has lapsed
POLL_IDLE = 12.0                 # visible but paused / nothing playing: nothing moves
POLL_HIDDEN_PLAYING = 8.0        # minimised or tray-only: the card is not on screen
POLL_HIDDEN_PAUSED = 30.0        # ...and nothing is playing either
POLL_FAST_WINDOW = 30.0          # a command / track change / launch stays fast this long
POLL_BACKOFF = 5.0               # ...after an error (offline / rate limited)
POLL_QUEUE = 10.0                # up-next refresh cadence while playing (one extra call each)
POLL_QUEUE_PAUSED = 45.0        # ...while paused: only an action here can change it
QUEUE_SETTLE = 3.0               # after a queue/play command, re-read the queue this long
UNDO_STEPS = 3                   # how many actions `undo` remembers
CANCEL_WATCH_MS = 20000          # poll fast this close to a track end while an undo-skip waits
TITLE_GAP_CHARS = 5              # blank space kept between the two titles, in characters
NEXT_SHARE = 0.45                # most of the card width the up-next block may take
TITLE_EDGE_REACH = 26            # px: closer than this to the box edge -> "..." + fade
TITLE_EDGE_PAD = 8               # px kept clear between the trailing "..." and the edge
TITLE_FADE_PX = 42               # px over which the trailing characters fade into the card
TITLE_FADE_MIN = 0.42            # the last character never fades below this much ink
BORDERLESS = True                # no OS title bar - we draw our own
CHROME_DROP = 31                 # borderless sits where the title bar used to be
# Launch: the window is built hidden, then shown at its final size and faded
# in (alpha 0 -> 1) - one step every FADE_IN_MS, FADE_IN_STEPS steps in all.
FADE_IN_STEPS = 10
FADE_IN_MS = 12
#: Taskbar identity. Without one, Windows groups the window under pythonw.exe and
#: draws the Python logo on the taskbar button even though the window has its own
#: icon (WM_GETICON is set - the taskbar just does not look at it). The pinned and
#: Start Menu shortcuts carry the same id, so pin and window are one button.
APP_ID = "PacketL0st.Curator"
FOCUS_LOG = Path(__file__).resolve().parent / "snapshots" / "focus.log"
DEBUG_LOG = Path(__file__).resolve().parent / "snapshots" / "debug.log"
DEBUG_HISTORY = 500        # lines the Debug window keeps; older ones scroll off the screen
DEBUG_SIZE = (600, 340)    # Debug panel size (width, height) when it opens


def log_focus(message: str) -> None:
    """Append a line to snapshots/focus.log - used to chase focus steals."""
    try:
        FOCUS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FOCUS_LOG.open("a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {message}\n")
    except OSError:
        pass


def foreground_is(widget: tk.Misc) -> bool:
    """True when the OS foreground window is this Tk window or its editor."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        mine = user32.GetAncestor(int(widget.winfo_id()), 2)      # GA_ROOT
        current = user32.GetForegroundWindow()
        if current in (mine, user32.GetParent(mine), user32.GetParent(user32.GetParent(mine))):
            return True
        return user32.GetWindowThreadProcessId(current, None) == os.getpid()
    except Exception:  # noqa: BLE001 - diagnostics must never break the app
        return True


def previous_window() -> int:
    """Whatever had focus before this process opened its window."""
    try:
        import ctypes

        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:  # noqa: BLE001
        return 0


def owning_process(hwnd: int) -> str:
    """Lower-case exe name behind a window handle."""
    if not hwnd:
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        user32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = k32.OpenProcess(0x1000, False, pid.value)      # QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ""
            return buf.value.rsplit("\\", 1)[-1].lower()
        finally:
            k32.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        return ""


SHELL_PROCESSES = {"explorer.exe", "python.exe", "pythonw.exe", "cmd.exe", "powershell.exe"}

MIC_RETRIES = 6        # auto-recovery attempts before the ring asks for a click
LISTEN_SECONDS = 15.0  # a wake phrase ("system command"/"hey spotify") opens this long
WAKE_NOTE = "Loop Opened - Listening"     # the single log row either wake phrase writes
LOOP_CLOSED_NOTE = "Loop Closed"          # ...and the row when the hands-free window times out
OFFLINE_NOTE = ("Offline - no internet connection. Spotify can still play downloaded "
                "songs; Curator needs internet to control it")
FEED_LINES = 5         # rows visible in the merged activity list
FEED_EXPANDED = 99     # rows shown after pressing the Log button
FEED_HISTORY = 500     # rows kept, so the log can be scrolled back through
PUMP_MS = 40           # ms between UI event-pump ticks (was 100: ring + rows lagged)
NEXT_ART = 26          # cover size of the "up next" preview on the right of the card
BAR_H = 20             # bar row: the playhead's time sits above the track inside it
# The toolbar row (Cmds .. Mic) is its own bar below the player card. Both
# panels reach 8 px past their widgets, so 24 px of pack padding leaves an even
# 8 px of backdrop between the player panel and the toolbar panel (they never
# touch) and another 8 px between the toolbar panel and the log shell.
TOOLBAR_GAP_TOP = 24
TOOLBAR_GAP_BOTTOM = 24
WHITE = "#ffffff"
NO_TRACK = "nothing playing"            # the idle sentinel the player poll reports
NO_TRACK_TITLE = "Nothing Playing"      # what the card shows while nothing plays
QUEUE_EMPTY = "queue empty"             # idle sentinel for the up-next preview
QUEUE_EMPTY_TITLE = "Queue Empty"       # what the preview shows with nothing queued


def listener_settings_key(config: dict) -> tuple:
    """The settings that change how the listener records or transcribes audio.

    Apply only needs to restart the listener when one of these changed. Changing
    the hold key, activation phrases, Debug on Startup, auto-update or headless
    takes effect without touching a healthy mic (and an open hands-free window
    must never be dropped for a setting the listener does not read).
    """
    local = config.get("local_stt") or {}
    cloud = config.get("cloud_stt") or {}
    return (
        int(config.get("mic_device", 0) or 0),
        int(config.get("voice_threshold", 900) or 900),
        int(config.get("voice_silence_ms", 450) or 450),
        int(config.get("voice_min_speech_ms", 150) or 150),
        int(config.get("voice_buffer_seconds", 8) or 8),
        bool(local.get("enabled")),
        str(local.get("model") or sc.RECOMMENDED_MODEL),
        bool(str(cloud.get("api_key") or "").strip()),
    )


def hand_focus_back(previous: int) -> None:
    """Option B: give focus back to the app that had it before we opened.

    Skipped when the previous window belongs to the shell or a console, because
    that means the curator was launched deliberately and should keep focus.
    """
    if not previous:
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        if not user32.IsWindow(previous):
            return
        owner = owning_process(previous)
        if not owner or owner in SHELL_PROCESSES:
            log_focus(f"kept focus (previous window was {owner or 'unknown'})")
            return
        user32.SetForegroundWindow(previous)
        log_focus(f"handed focus back to {owner}")
    except Exception:  # noqa: BLE001
        pass


def blend(fg: str, bg: str, t: float) -> str:
    """Mix two hex colours: t=0 gives bg, t=1 gives fg."""
    try:
        f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
        return "#%02x%02x%02x" % tuple(int(bc + (fc - bc) * t) for fc, bc in zip(f, b))
    except (ValueError, IndexError, TypeError):
        return bg


def pressed_shade(colour: str) -> str:
    """A visibly darker version of a button colour, for the pressed state."""
    return blend(BG, colour, 0.62)


def button_face() -> str:
    """Resting fill of a clickable button: PANEL2 lifted a touch towards the accent.

    Just enough for a button to read as its own surface on the card, without
    becoming a bright block against the dark template.
    """
    return blend(ACCENT, PANEL2, 0.08)


def button_edge(hot: bool = False) -> str:
    """1 px outline around a clickable button; one step brighter while hovered."""
    return blend(ACCENT, PANEL2, 0.55 if hot else 0.34)


def pressable(button) -> "tk.Button":
    """Give a button its pressed + hover feedback.

    Tk's own sunken border flashes light on a dark theme, and its highlight ring
    does not draw on Button at all on Windows (measured), so the outline is the
    1 px frame that flat_button() / chip_button() wrap around the widget: hovering
    brightens that frame, holding the mouse down darkens the fill.
    activebackground is pinned too, or Tk's own press state fights it. The resting
    fill lives on the widget so a toggle button (Mic, Log) can change it without
    the press handler snapping back to the old one.
    """
    button._resting_bg = button.cget("bg")          # noqa: SLF001 - widget state
    held = pressed_shade(button._resting_bg)
    button.configure(bd=0, highlightthickness=0, activebackground=held,
                     activeforeground=button.cget("fg"), relief="flat",
                     cursor="hand2")

    def edge(hot: bool) -> None:
        frame = getattr(button, "_edge_frame", None)
        if frame is not None and frame.winfo_exists():
            frame.configure(bg=button_edge(hot))

    def down(_event=None) -> None:
        button.configure(bg=pressed_shade(button._resting_bg))

    def up(_event=None) -> None:
        button.configure(bg=button._resting_bg)

    button.bind("<ButtonPress-1>", down)
    button.bind("<ButtonRelease-1>", up)
    button.bind("<Leave>", up)          # released off the widget: un-depress
    button.bind("<Enter>", lambda _e: edge(True), add="+")
    button.bind("<Leave>", lambda _e: edge(False), add="+")
    return button


def flat_button(master, text: str, *, command=None, fg: "str | None" = None,
                width: int = 5, padx=0, box: int = 0) -> tk.Button:
    """A defined, pressable button: 1 px edge frame + theme-matched face.

    The frame is packed (side left) where the button goes and the Button inside
    it is returned, so callers keep configuring it exactly as before. Font size
    follows the Text scale setting; Larger buttons adds padding and one point.

    `box` pins the outer frame to an exact pixel height (0 = natural size). Tk
    Button heights are measured in text lines, so the toolbar row uses this to
    give every button - and the transport canvases beside them - one box height,
    which is what keeps the whole row aligned top and bottom.
    """
    big = LARGER_BUTTONS
    frame = tk.Frame(master, bg=button_edge(), bd=0, highlightthickness=0)
    frame.pack(side="left", padx=padx)
    button = tk.Button(frame, text=text, bg=button_face(), fg=fg or FG, width=width,
                       relief="flat", bd=0, highlightthickness=0,
                       font=fs(8 + (1 if big else 0)),
                       padx=4 if big else 2, pady=3 if big else 0, command=command)
    if box:
        frame.pack_propagate(False)
        frame.configure(width=button.winfo_reqwidth() + 2, height=box)
        button.pack(fill="both", expand=True, padx=1, pady=1)
    else:
        button.pack(padx=3 if big else 1, pady=3 if big else 1)
    button._edge_frame = frame            # noqa: SLF001 - pressable() recolours it
    return pressable(button)


def chip_button(master, text: str, *, fg: str, command, hot_fg: "str | None" = None,
                font=None, padx: int = 6, pady: int = 1, width: int = 0,
                side: str = "right", pack_padx=0) -> tk.Label:
    """Header control (minimise / close): just the glyph, on the header colour.

    No frame and no face - the glyph blends into whatever header band it sits
    on, and only brightens to hot_fg while hovered, so the window controls stay
    subtle instead of reading as two outlined boxes.
    """
    try:
        band = str(master.cget("bg"))
    except tk.TclError:
        band = HEADER_BG
    label = tk.Label(master, text=text, bg=band, fg=fg, font=font or fs(10),
                     cursor="hand2", padx=padx, pady=pady, width=width,
                     bd=0, highlightthickness=0)
    label.pack(side=side, padx=pack_padx)

    def hover(hot: bool) -> None:
        if label.winfo_exists():
            label.configure(fg=(hot_fg or fg) if hot else fg)

    label.bind("<Button-1>", lambda _e: command())
    label.bind("<Enter>", lambda _e: hover(True), add="+")
    label.bind("<Leave>", lambda _e: hover(False), add="+")
    return label


class Tooltip:
    """Small delayed tooltip - Tk has none, and the settings need explaining."""

    def __init__(self, widget, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip = None
        self._after = None
        widget._tooltip = self            # noqa: SLF001 - lets tests open it directly
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._after = self.widget.after(self.delay, self._show)

    def _show(self) -> None:
        self._after = None
        if self.tip or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        try:
            self.tip.attributes("-topmost", True)
        except Exception:  # noqa: BLE001 - cosmetic
            pass
        tk.Label(self.tip, text=self.text, bg=PANEL2, fg=FG, justify="left",
                 wraplength=320, padx=7, pady=4, bd=0,
                 font=("Segoe UI", 8)).pack()
        self.tip.wm_geometry(f"+{x}+{y}")

    def _hide(self, _event=None) -> None:
        if self._after:
            self.widget.after_cancel(self._after)
            self._after = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def _draw_icon(d, icon: str, colour: str, cutout: str, cx: float, cy: float,
               u: float) -> None:
    """Paint one transport icon into a PIL ImageDraw at supersampled scale.

    The artwork follows the Spotify player: a solid disc with a cut-out triangle
    for play (cut-out bars for pause), a bar + triangle for back / next, two
    crossing arrows for shuffle and a looped arrow for repeat (a small 1 inside
    it for repeat-one). Coordinates are design pixels for the 18 px button row,
    relative to the button centre; `u` is how many real (supersampled) pixels one
    design pixel is. `cutout` is the button face the play/pause disc is cut with.
    """
    def pt(x, y):
        return (cx + x * u, cy + y * u)

    def stroke(px):
        return max(1, int(round(px * u)))

    def bar(points, width):
        d.line([pt(*p) for p in points], fill=colour, width=stroke(width), joint="curve")
        r = width / 2.0
        for x, y in (points[0], points[-1]):       # round caps
            d.ellipse([pt(x - r, y - r), pt(x + r, y + r)], fill=colour)

    if icon in ("play", "pause"):
        r = 7.4
        d.ellipse([pt(-r, -r), pt(r, r)], fill=colour)
        if icon == "play":
            d.polygon([pt(-1.7, -3.2), pt(3.6, 0), pt(-1.7, 3.2)], fill=cutout)
        else:
            for x0, x1 in ((-2.5, -0.9), (0.9, 2.5)):
                d.rounded_rectangle([pt(x0, -3.2), pt(x1, 3.2)], radius=0.6 * u, fill=cutout)
    elif icon == "prev":
        d.rounded_rectangle([pt(-5.5, -5.3), pt(-3.3, 5.3)], radius=1.1 * u, fill=colour)
        d.polygon([pt(5.6, -5.3), pt(5.6, 5.3), pt(-2.2, 0)], fill=colour)
    elif icon == "next":
        d.polygon([pt(-5.6, -5.3), pt(-5.6, 5.3), pt(2.2, 0)], fill=colour)
        d.rounded_rectangle([pt(3.3, -5.3), pt(5.5, 5.3)], radius=1.1 * u, fill=colour)
    elif icon == "shuffle":
        for yy in (-4.0, 4.0):
            bar([(-5.9, -yy), (-3.6, -yy), (0.9, yy), (3.0, yy)], 1.45)
            d.polygon([pt(6.3, yy), pt(3.1, yy - 2.5), pt(3.1, yy + 2.5)], fill=colour)
    else:                                   # repeat / repeat-one
        d.rounded_rectangle([pt(-6.4, -5.2), pt(6.4, 3.4)], radius=2.6 * u,
                            outline=colour, width=stroke(1.7))
        d.rectangle([pt(-4.0, 2.2), pt(-2.4, 4.6)], fill=(0, 0, 0, 0))     # the gap
        d.polygon([pt(-2.4, 3.4), pt(1.2, 1.0), pt(1.2, 5.8)], fill=colour)  # arrowhead
        if icon == "repeat-one":
            bar([(0.0, -3.0), (0.0, 0.9)], 1.4)
            bar([(-1.3, -1.6), (0.0, -3.0)], 1.4)


def render_icon(icon: str, colour: str, cutout: str, width: int, height: int):
    """One toolbar icon as an RGBA PIL image: drawn at 4x, scaled down with LANCZOS."""
    from PIL import Image, ImageDraw  # noqa: PLC0415 - optional at import time

    scale = 4
    img = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    _draw_icon(ImageDraw.Draw(img), icon, colour, cutout,
               width * scale / 2.0, height * scale / 2.0, scale * height / 18.0)
    return img.resize((width, height), Image.LANCZOS)


def icon_photo(icon: str, colour: str, cutout: str, width: int, height: int, master):
    """Cached Tk photo of one icon, kept on the window it belongs to.

    A theme Apply rebuilds the widgets but keeps the same Tk root, so the cache
    survives it; a new window starts with a fresh cache and the old photos die
    with their root.
    """
    from PIL import ImageTk  # noqa: PLC0415 - optional at import time

    root = master.winfo_toplevel()
    cache = root.__dict__.setdefault("_icon_photos", {})
    key = (icon, colour, cutout, width, height)
    photo = cache.get(key)
    if photo is None:
        photo = ImageTk.PhotoImage(render_icon(icon, colour, cutout, width, height),
                                   master=root)
        cache[key] = photo
    return photo


class IconButton(tk.Canvas):
    """Flat button that draws its own icon, centred by geometry, not font metrics.

    Text glyphs sit wherever the font decides, which is why the old transport
    arrows looked off-centre. Every transport icon is rendered with PIL at 4x and
    scaled down (render_icon), so the disc, triangles and arrows are smooth
    instead of Tk's pixel-stepped polygons; the cog keeps its Tk drawing. Without
    PIL the canvas primitives (with the NUDGE table) are the fallback.
    """

    WIDTH, HEIGHT = 26, 18
    # Toggle icons: `lit` (on) draws them in the accent colour, off draws them
    # dim, so shuffle / repeat state reads at a glance - like the reference.
    TOGGLES = ("shuffle", "repeat", "repeat-one")
    # Fallback (no PIL) only: Tk paints these primitives a pixel or two up-left of
    # the coordinates it is given, and the prev/next bar + triangle pair is not
    # symmetric about cx, so the artwork sat visibly off-centre inside its button.
    # Measured from captured pixels (face margins in the 26x18 interior): prev had
    # 6 px left / 9 right and 4 top / 6 bottom, next 4/6 top-bottom, pause 9/11
    # left-right and 3/5 top-bottom; play was already 9/9 and 4/5. The nudge per
    # icon puts the painted box dead centre. The PIL artwork needs no nudge.
    NUDGE = {"prev": (1, 1), "next": (0, 1), "play": (0, 0), "pause": (1, 1)}

    def __init__(self, master, icon: str, command, lit: bool = False):
        # Larger buttons (Accessibility) grows the transport a little too.
        if LARGER_BUTTONS:
            self.WIDTH, self.HEIGHT = 32, 22
        # The 1 px highlight ring is the button's outline: Tk does draw it on a
        # Canvas (it does not on Button), and it keeps the icon's bbox untouched.
        super().__init__(master, width=self.WIDTH, height=self.HEIGHT, bg=button_face(),
                         highlightthickness=1, highlightbackground=button_edge(),
                         highlightcolor=button_edge(hot=True), bd=0, cursor="hand2")
        self.command = command
        self.icon = icon
        self.enabled = True          # False = Spotify says this action is blocked
        self.lit = bool(lit)         # True = toggle on (shuffle / repeat)
        self._pressed = False
        self._photo = None
        self.draw()
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self.bind("<Leave>", self._leave)
        self.bind("<Enter>", lambda _e: self.configure(highlightbackground=button_edge(True)),
                  add="+")
        self.bind("<Leave>", lambda _e: self.configure(highlightbackground=button_edge()),
                  add="+")

    def set_icon(self, icon: str) -> None:
        """Swap the artwork (play <-> pause, repeat <-> repeat-one) in place."""
        if icon != self.icon:
            self.icon = icon
            self.draw()

    def set_enabled(self, enabled: bool) -> None:
        """Greyed-out and inert when the player forbids the action."""
        if enabled != self.enabled:
            self.enabled = enabled
            self.configure(cursor="hand2" if enabled else "")
            self.draw()

    def set_lit(self, lit: bool) -> None:
        """Toggle state (shuffle / repeat): accent when on, dim when off."""
        if bool(lit) != self.lit:
            self.lit = bool(lit)
            self.draw()

    def _colour(self) -> str:
        if not self.enabled:
            return blend(MUTED, PANEL2, 0.55)
        if self.icon in self.TOGGLES:
            return ACCENT if self.lit else blend(MUTED, PANEL2, 0.35)
        return FG

    def draw(self) -> None:
        face = button_face()
        shown = pressed_shade(face) if self._pressed else face
        self.configure(bg=shown)
        self.delete("all")
        dy = 1 if self._pressed else 0      # the icon sinks a pixel while held
        colour = self._colour()
        if self.icon != "cog":
            try:
                self._photo = icon_photo(self.icon, colour, shown,
                                         self.WIDTH, self.HEIGHT, self)
                self.create_image(self.WIDTH // 2, self.HEIGHT // 2 + dy,
                                  image=self._photo)
                return
            except Exception:  # noqa: BLE001 - no PIL: fall back to canvas shapes
                pass
        self._draw_fallback(colour, dy)

    def _draw_fallback(self, colour: str, dy: int) -> None:
        """Canvas-drawn icons: the cog, and every icon when PIL is missing."""
        ox, oy = self.NUDGE.get(self.icon, (0, 0))
        cx, cy = self.WIDTH // 2 + ox, self.HEIGHT // 2 + oy
        if self.icon == "prev":
            self.create_line(cx - 5, cy - 4 + dy, cx - 5, cy + 4 + dy, fill=colour, width=2)
            self.create_polygon(cx + 5, cy - 4 + dy, cx - 4, cy + dy, cx + 5, cy + 4 + dy,
                                fill=colour, outline="")
        elif self.icon == "next":
            self.create_polygon(cx - 5, cy - 4 + dy, cx + 4, cy + dy, cx - 5, cy + 4 + dy,
                                fill=colour, outline="")
            self.create_line(cx + 5, cy - 4 + dy, cx + 5, cy + 4 + dy, fill=colour, width=2)
        elif self.icon == "play":
            self.create_polygon(cx - 3, cy - 5 + dy, cx + 5, cy + dy, cx - 3, cy + 5 + dy,
                                fill=colour, outline="")
        elif self.icon == "cog":
            # Settings: a toothed ring, same weight and round caps as the transport
            # icons, so it sits in the same family as play / pause / next.
            self.create_oval(cx - 2, cy - 2 + dy, cx + 2, cy + 2 + dy, outline=colour, width=2)
            for step in range(8):
                angle = math.radians(step * 45)
                self.create_line(cx + math.cos(angle) * 3, cy + math.sin(angle) * 3 + dy,
                                 cx + math.cos(angle) * 5, cy + math.sin(angle) * 5 + dy,
                                 fill=colour, width=2, capstyle="round")
        elif self.icon in ("shuffle", "repeat", "repeat-one"):
            glyph = {"shuffle": "\u21c4", "repeat": "\u21bb",
                     "repeat-one": "\u21bb"}[self.icon]
            self.create_text(cx, cy + dy, text=glyph, fill=colour,
                             font=("Segoe UI Symbol", max(8, self.HEIGHT - 8)))
        else:                               # pause
            self.create_line(cx - 2, cy - 5 + dy, cx - 2, cy + 5 + dy, fill=colour, width=2)
            self.create_line(cx + 2, cy - 5 + dy, cx + 2, cy + 5 + dy, fill=colour, width=2)

    def _down(self, _event=None) -> None:
        if not self.enabled:
            return
        self._pressed = True
        self.draw()

    def _up(self, _event=None) -> None:
        was, self._pressed = self._pressed, False
        self.draw()
        if was and self.enabled and self.command:
            self.command()

    def _leave(self, _event=None) -> None:
        if self._pressed:
            self._pressed = False
            self.draw()


def ring_photo(size: int, pct: float, colour: str, track: str, active: bool,
               master=None):
    """Antialiased mic ring: drawn at 4x then downsampled.

    Tk canvas arcs are not antialiased - that is why the old ring looked
    pixelated. PIL + LANCZOS gives clean edges and a red arc that actually reads
    at low mic levels.
    """
    from PIL import Image, ImageDraw, ImageTk  # noqa: PLC0415 - optional at import time

    scale = 4
    big = size * scale
    unit = size / 32.0                    # strokes were drawn for the old 32 px ring
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = max(2, round(3 * unit * scale))
    line = max(1, round(2 * unit * scale))
    box = (pad, pad, big - pad, big - pad)
    draw.ellipse(box, outline=track, width=line)
    if active:
        if pct > 0.01:
            draw.arc(box, start=-90, end=-90 + 360 * pct, fill=colour,
                     width=max(1, round(3 * unit * scale)))
        if pct > 0.55:                        # solid centre once it is properly loud
            radius = int((1.5 + 4.5 * pct) * unit * scale)
            mid = big // 2
            draw.ellipse((mid - radius, mid - radius, mid + radius, mid + radius), fill=colour)
    else:
        # ring present, recording not: the mute slash
        draw.line((pad * 1.7, big - pad * 1.7, big - pad * 1.7, pad * 1.7),
                  fill=track, width=line)
    return ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS), master=master)


def close_other_instances(wait: float = 6.0) -> bool:
    """Ask any other curator window to close, so only one ever runs.

    The old window is shut down with WM_CLOSE, which runs its own quit path
    (listener terminated, window destroyed) instead of killing the process.
    The request is re-posted every 1.2 s until the old window is gone: a window
    that is still starting up can miss the first WM_CLOSE, and giving up after
    a couple of seconds made the shortcut look dead (window flashes, then both
    instances are gone). Returns False only when an older window really will
    not close; the caller then exits rather than leaving two windows on screen.
    """
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010

        def curator_windows() -> list:
            found = []

            def visit(hwnd, _lparam):
                # Tk windows only: the panels title themselves Settings/Commands/...,
                # and the console from `curator.py launch` is class ConsoleWindowClass.
                # A headless (tray-only) Curator has no visible window, so visibility
                # is not required - its hidden "Curator" root is closed the same way.
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls, 64)
                if not cls.value.startswith("Tk"):
                    return True
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == os.getpid():
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length:
                    title = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, title, length + 1)
                    if title.value == "Curator":
                        found.append(hwnd)
                return True

            user32.EnumWindows(
                ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(visit), 0)
            return found

        others = curator_windows()
        if not others:
            return True
        deadline = time.monotonic() + wait
        repost_at = 0.0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= repost_at:
                for hwnd in curator_windows():
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                repost_at = now + 1.2
            if not curator_windows():
                log_focus(f"closed {len(others)} earlier curator window(s)")
                return True
            time.sleep(0.1)
        log_focus("an earlier curator window refused to close - this launch exits")
        return False
    except Exception as exc:  # noqa: BLE001 - never block startup on this
        log_focus(f"single-instance check failed: {exc}")
        return True


def mmss(ms: float) -> str:
    """Milliseconds as m:ss."""
    seconds = max(0, int(ms // 1000))
    return f"{seconds // 60}:{seconds % 60:02d}"


def readable_on(colour: str) -> str:
    """Black or white text for a swatch, so a hex code stays legible on any colour."""
    try:
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, IndexError, TypeError):
        return "#111111"
    return "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.55 else "#f2f2f2"


# ------------------------------------------------------- backdrop rendering
def _rgb(colour) -> "tuple[int, int, int]":
    """Hex or RGB tuple -> (r, g, b); bad values become black."""
    try:
        if isinstance(colour, str):
            h = colour.strip().lstrip("#")
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        return (int(colour[0]), int(colour[1]), int(colour[2]))
    except (ValueError, IndexError, TypeError):
        return (0, 0, 0)


def _hex(rgb_values) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in tuple(rgb_values)[:3])


def _colour_distance(first: str, second: str) -> float:
    a, b = _rgb(first), _rgb(second)
    return float(sum((x - y) ** 2 for x, y in zip(a, b))) ** 0.5


def hue_palette(hue: float) -> list:
    """Three harmonious glow colours for a hue (0-360) - the Custom hue source."""
    import colorsys
    out = []
    for offset, light in ((0, 0.58), (42, 0.64), (-48, 0.56)):
        r, g, b = colorsys.hls_to_rgb(((float(hue) + offset) % 360) / 360.0, light, 0.72)
        out.append(_hex((r * 255, g * 255, b * 255)))
    return out


def backdrop_palette(theme: dict, art_colors=None) -> list:
    """The three glow colours for the current background: album / preset / hue."""
    source = str(theme.get("palette_source") or "preset")
    if source == "album" and art_colors:
        picked = [c for c in art_colors if isinstance(c, str) and c.startswith("#")]
        if picked:
            while len(picked) < 3:
                picked.append(picked[len(picked) % len(picked)])
            return picked[:3]
    if source == "custom":
        return hue_palette(float(theme.get("custom_hue") or 265))
    accents = theme.get("backdrop_accents") or []
    picked = [c for c in accents if isinstance(c, str) and c.startswith("#")]
    if not picked:
        picked = [theme.get("accent") or "#8B5CF6", theme.get("accent2") or "#EC4899"]
    while len(picked) < 3:
        picked.append(picked[len(picked) % len(picked)])
    return picked[:3]


def extract_palette(image) -> list:
    """Pick up to three usable glow colours from PIL album art; [] when it fails."""
    try:
        from PIL import Image  # noqa: PLC0415 - Pillow is optional at import time
        small = image.convert("RGB").resize((48, 48))
        method = getattr(getattr(Image, "Quantize", Image), "MEDIANCUT", 0)
        quant = small.quantize(colors=6, method=method)
        pal = quant.getpalette() or []
        counts = sorted(quant.getcolors() or [], reverse=True)
    except Exception:  # noqa: BLE001 - colour extraction is best-effort
        return []
    picked: list = []
    for _count, index in counts:
        r, g, b = pal[index * 3:index * 3 + 3]
        top, low = max(r, g, b), min(r, g, b)
        if top < 45 or (top - low) < 18:      # near-black or grey: not a glow colour
            continue
        colour = _hex((r, g, b))
        if all(_colour_distance(colour, other) > 42 for other in picked):
            picked.append(colour)
        if len(picked) == 3:
            break
    lifted = []
    for colour in picked:
        r, g, b = _rgb(colour)
        top = max(r, g, b)
        if 0 < top < 130:                     # dark covers need lifting to read as glow
            k = 130 / top
            r, g, b = min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k))
        lifted.append(_hex((r, g, b)))
    return lifted


def _vgrad(size, top, bottom, fade=(0.0, 1.0)):
    """Vertical gradient strip resized to `size`.

    `fade` is the slice of the height (0..1) over which `top` blends into
    `bottom`; above it the strip is flat `top`, below it flat `bottom`. The
    default fades over the whole height, as before. The merged shell uses this
    to keep the log area flat, fade across the seam and stay flat on the input
    area - so the seam reads as a soft fade, not a line or a lighter band.
    """
    from PIL import Image  # noqa: PLC0415
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    top_rgb, bot_rgb = _rgb(top), _rgb(bottom)
    f0, f1 = fade
    span = max(1e-6, f1 - f0)
    strip = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        k = 0.0 if t <= f0 else 1.0 if t >= f1 else (t - f0) / span
        strip.putpixel((0, y), tuple(int(round(top_rgb[i] + (bot_rgb[i] - top_rgb[i]) * k))
                                     for i in range(3)))
    return strip.resize((w, h))


def _add_glow(img, colour, cx: float, cy: float, rad: float, strength: float):
    from PIL import Image, ImageChops, ImageOps  # noqa: PLC0415
    w, h = img.size
    r = max(4, int(rad))
    grad = Image.radial_gradient("L").resize((2 * r, 2 * r), Image.BILINEAR)
    safe = max(0.0, min(1.0, float(strength)))
    grad = ImageOps.invert(grad).point(lambda v: int((v / 255) ** 1.5 * 255 * safe))
    mask = Image.new("L", (w, h), 0)
    ox, oy = int(cx - r), int(cy - r)
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(w, ox + 2 * r), min(h, oy + 2 * r)
    if x1 <= x0 or y1 <= y0:
        return img
    mask.paste(grad.crop((x0 - ox, y0 - oy, x1 - ox, y1 - oy)), (x0, y0))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    glow.paste(Image.new("RGB", (w, h), _rgb(colour)), (0, 0), mask)
    return ImageChops.screen(img, glow)


def _add_ribbon(img, colour, y0f: float, amp_f: float, freq: float, phase: float,
                thick_f: float, strength: float, blur_frac: float):
    """One soft silk/aurora band (a sine strip, blurred, screened on)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: PLC0415
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    top_pts, bot_pts = [], []
    for x in range(-60, w + 61, 10):
        t = x / max(1, w)
        wob = math.sin(t * freq + phase) + 0.32 * math.sin(t * freq * 2.1 + phase * 1.8)
        y = y0f * h + amp_f * h * wob
        top_pts.append((x, y - thick_f * h * (0.75 + 0.25 * math.sin(t * 3.0 + phase))))
        bot_pts.append((x, y + thick_f * h * (0.75 + 0.25 * math.cos(t * 2.6 + phase))))
    draw.polygon(top_pts + bot_pts[::-1], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1, h * blur_frac)))
    mask = mask.point(lambda v: int(v * max(0.0, min(1.0, strength))))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    glow.paste(Image.new("RGB", (w, h), _rgb(colour)), (0, 0), mask)
    return ImageChops.screen(img, glow)


def _add_waves(img, colours):
    """Layered sine-wave fills over the lower half (the Ocean Tide style)."""
    from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415
    w, h = img.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    for colour, ybase, amp, freq, phase, alpha in colours:
        pts = [(x, ybase * h + amp * h * math.sin(x / max(1, w) * freq + phase))
               for x in range(-20, w + 21, 8)]
        pts += [(w, h), (0, h)]
        draw.polygon(pts, fill=_rgba(colour, int(alpha)))
    ov = ov.filter(ImageFilter.GaussianBlur(max(1, int(h * 0.004))))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _add_stars(img, n: int = 100, seed: int = 11, phase: float = 0.0):
    from PIL import Image, ImageDraw  # noqa: PLC0415
    import random
    w, h = img.size
    rnd = random.Random(seed)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    for _ in range(max(0, int(n))):
        x = rnd.uniform(0, w)
        y = rnd.uniform(0, h * 0.8)
        rr = rnd.choice([0.5, 0.6, 0.8, 1.0, 1.4]) * max(0.7, w / 900.0)
        twinkle = 0.65 + 0.35 * math.sin(phase * 2 * math.pi + x * 0.05)
        draw.ellipse((x - rr, y - rr, x + rr, y + rr),
                     fill=(255, 255, 255, int(rnd.randint(45, 140) * twinkle)))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _rgba(colour, alpha: int = 255) -> tuple:
    r, g, b = _rgb(colour)
    return (r, g, b, max(0, min(255, int(alpha))))


def paint_backdrop(theme: dict, size, art_colors=None, phase: float = 0.0):
    """Build the window backdrop as a PIL RGB image.

    Styles mirror the reference: nebula glows, silk folds, aurora ribbons, bloom
    blobs, ocean waves and a plain gradient. `phase` (0..1) shifts the glows or
    ribbons a little so a handful of pre-rendered frames can be cycled for
    optional motion instead of redrawing every frame.
    """
    from PIL import Image, ImageChops, ImageEnhance, ImageFilter  # noqa: PLC0415
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    solid = str(theme.get("preset")) == "mono" or str(theme.get("bg_style")) == "mono"
    if solid:
        return Image.new("RGB", (w, h), (0, 0, 0))
    base_col = _rgb(theme.get("bg") or "#07060F")
    accents = backdrop_palette(theme, art_colors)

    # base layer: a custom picture (cover-fit), or a dark gradient from the palette
    custom_path = str(theme.get("custom_bg") or "").strip()
    custom = None
    if custom_path:
        try:
            path = Path(custom_path).expanduser()
            if path.is_file():
                custom = Image.open(path).convert("RGB")
        except Exception:  # noqa: BLE001 - a bad custom image falls back to the gradient
            custom = None
    if custom is not None:
        scale = max(w / custom.width, h / custom.height)
        nw, nh = max(1, int(custom.width * scale)), max(1, int(custom.height * scale))
        custom = custom.resize((nw, nh), Image.BILINEAR)
        left, top = (nw - w) // 2, (nh - h) // 2
        img = custom.crop((left, top, left + w, top + h))
    else:
        dark_top = _hex(tuple(c * 0.55 for c in base_col))
        dark_bottom = _hex(tuple(min(255, c * 0.9 + a * 0.035)
                                 for c, a in zip(base_col, _rgb(accents[1]))))
        img = _vgrad((w, h), dark_top, dark_bottom)

    style = str(theme.get("bg_style") or "nebula")
    pattern = max(0.4, float(theme.get("pattern_size") or 100) / 100.0)
    reverse = -1.0 if str(theme.get("pattern_direction")) == "reverse" else 1.0
    shift = phase * 2 * math.pi

    if style == "nebula":
        for i, (colour, fx, fy, fr, st) in enumerate((
            (accents[0], 0.14, 0.16, 0.52, 0.62),
            (accents[1], 0.88, 0.10, 0.50, 0.52),
            (accents[2], 0.80, 0.90, 0.55, 0.48),
            (accents[0], 0.45, 0.80, 0.40, 0.32),
        )):
            wob_x = 0.015 * math.sin(shift + i * 1.7)
            wob_y = 0.015 * math.cos(shift + i * 1.3)
            img = _add_glow(img, colour, (fx + wob_x) * w, (fy + wob_y) * h, fr * w, st)
        img = _add_stars(img, n=int(30 + pattern * 70), seed=11, phase=phase)
    elif style == "silk":
        img = _add_ribbon(img, accents[0], 0.32, 0.10, 2.6 * pattern, 0.2 + shift, 0.17, 0.62, 0.055)
        img = _add_ribbon(img, accents[1], 0.58, 0.13, 2.2 * pattern,
                          1.7 + shift * reverse, 0.16, 0.55, 0.060)
        img = _add_ribbon(img, accents[2], 0.84, 0.09, 3.0 * pattern, 3.1 - shift, 0.13, 0.42, 0.060)
    elif style == "aurora":
        img = _add_glow(img, accents[1], 0.30 * w, 0.20 * h, 0.50 * w, 0.28)
        img = _add_ribbon(img, accents[0], 0.30, 0.075, 4.2 * pattern, 0.4 + shift, 0.045, 0.72, 0.024)
        img = _add_ribbon(img, accents[1], 0.46, 0.100, 3.4 * pattern,
                          2.0 + shift * reverse, 0.050, 0.62, 0.026)
        img = _add_ribbon(img, accents[2], 0.64, 0.070, 4.8 * pattern, 4.0 - shift, 0.040, 0.58, 0.024)
    elif style == "bloom":
        for i, (colour, fx, fy, fr, st) in enumerate((
            (accents[0], 0.18, 0.82, 0.55, 0.60),
            (accents[1], 0.74, 0.24, 0.55, 0.60),
            (accents[2], 0.52, 0.62, 0.42, 0.50),
            (accents[0], 0.92, 0.88, 0.40, 0.42),
            (accents[1], 0.06, 0.12, 0.35, 0.30),
        )):
            wob_x = 0.02 * math.sin(shift + i * 1.4)
            wob_y = 0.02 * math.cos(shift + i * 1.1)
            img = _add_glow(img, colour, (fx + wob_x) * w, (fy + wob_y) * h, fr * w,
                            st * (0.9 + 0.1 * math.sin(shift + i)))
    elif style == "waves":
        img = _add_glow(img, accents[0], 0.22 * w, 0.12 * h, 0.50 * w, 0.34)
        img = _add_waves(img, [
            (accents[1], 0.66, 0.035, 5.2 * pattern, 0.3 + shift, 105),
            (accents[0], 0.76, 0.045, 4.4 * pattern, 1.9 + shift * reverse, 95),
            (accents[2], 0.86, 0.030, 6.0 * pattern, 3.5 + shift, 90),
        ])
    elif style == "gradient":
        bottom = _hex(tuple(min(255, c * 0.75 + a * 0.25)
                            for c, a in zip(base_col, _rgb(accents[0]))))
        img = _vgrad((w, h), _hex(tuple(c * 0.55 for c in base_col)), bottom)
        img = _add_glow(img, accents[2], (0.85 + 0.02 * math.sin(shift)) * w, 0.10 * h, 0.50 * w, 0.45)
    else:  # unknown style: nebula-like fallback
        img = _add_glow(img, accents[0], 0.2 * w, 0.2 * h, 0.5 * w, 0.5)

    blur = max(0.0, min(40.0, float(theme.get("backdrop_blur") or 0))) * 0.45
    if blur >= 0.5:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    dim = max(0.0, min(85.0, float(theme.get("backdrop_dim") or 0)))
    if dim > 0:
        img = ImageEnhance.Brightness(img).enhance(max(0.2, 1.0 - dim / 100.0 * 0.65))
    for key, enhancer in (("brightness", ImageEnhance.Brightness),
                          ("saturation", ImageEnhance.Color),
                          ("contrast", ImageEnhance.Contrast)):
        value = max(0.0, float(theme.get(key) or 100) / 100.0)
        if abs(value - 1.0) > 0.01:
            img = enhancer(img).enhance(value)
    vig = max(0.0, min(100.0, float(theme.get("vignette") or 0))) / 100.0
    if vig > 0.01:
        grad = Image.radial_gradient("L").resize((w, h), Image.BILINEAR)
        alpha = grad.point(lambda v: int(max(0, v - 55) * (vig * 0.95)))
        black = Image.new("RGBA", (w, h), (0, 0, 0, 255))
        black.putalpha(alpha)
        img = Image.alpha_composite(img.convert("RGBA"), black).convert("RGB")
    grain = max(0.0, min(30.0, float(theme.get("grain") or 0))) / 100.0
    if grain > 0.005:
        noise = Image.effect_noise((w, h), 26).convert("RGB")
        img = Image.blend(img, ImageChops.overlay(img, noise), min(0.6, grain * 2.4))
    return img


def draw_stage_panels(img, specs, theme: dict):
    """Composite the rounded panels (player card, log, input) onto a backdrop image.

    Each panel is drawn 3x supersampled into its own small layer and scaled down
    with LANCZOS: PIL shapes are not antialiased at 1x, which is what made the
    rounded corners and their 1 px rim look pixel-stepped.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps  # noqa: PLC0415
    w, h = img.size
    solid = str(theme.get("preset")) == "mono" or str(theme.get("bg_style")) == "mono"
    rgba = img.convert("RGBA")
    ss = 3                                   # supersample factor for the corners
    pad = 12                                 # room for the drop shadow around a panel

    def put(src, px, py):
        """alpha_composite `src` at (px, py), clipped to the window edges."""
        x0, y0 = max(0, px), max(0, py)
        x1, y1 = min(w, px + src.width), min(h, py + src.height)
        if x1 > x0 and y1 > y0:
            rgba.alpha_composite(src.crop((x0 - px, y0 - py, x1 - px, y1 - py)), (x0, y0))

    for spec in specs:
        x, y, pw, ph = (int(round(v)) for v in spec["rect"])
        pw, ph = max(4, pw), max(4, ph)
        radius = max(2, int(spec.get("radius", 16)))
        fill = spec.get("fill") or "#15122B"
        border = spec.get("border") or "#ffffff"
        border_alpha = 235 if solid else int(spec.get("border_alpha", 58))
        # one supersampled layer for this panel, in panel-local coordinates
        size = ((pw + 2 * pad) * ss, (ph + 2 * pad) * ss)
        ox, oy = pad * ss, pad * ss
        pw_s, ph_s = pw * ss, ph * ss
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        if not solid:
            shadow = Image.new("RGBA", size, (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle(
                (ox + ss, oy + 3 * ss, ox + pw_s - ss, oy + ph_s + 3 * ss),
                radius=radius * ss, fill=(0, 0, 0, 130))
            layer = Image.alpha_composite(layer,
                                          shadow.filter(ImageFilter.GaussianBlur(6 * ss)))
        fade = spec.get("fade")
        if isinstance(fill, (tuple, list)) and len(fill) == 2:
            # vertical gradient panel (the merged log + command shell: top -> bottom).
            # With a "fade" (window-y range of the seam between log and input) the
            # fill is flat fill[0] above it, blends across it and is flat fill[1]
            # below it: the gap between the two boxes becomes a soft fade from the
            # log colour to the input colour instead of a flat lighter band.
            mask = Image.new("L", (pw_s, ph_s), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw_s - 1, ph_s - 1),
                                                   radius=radius * ss, fill=255)
            if fade:
                t0 = max(0.0, min(1.0, (float(fade[0]) - y) / max(1, ph)))
                t1 = max(0.0, min(1.0, (float(fade[1]) - y) / max(1, ph)))
                panel = _vgrad((pw_s, ph_s), fill[0], fill[1], (t0, t1)).convert("RGBA")
            else:
                panel = _vgrad((pw_s, ph_s), fill[0], fill[1]).convert("RGBA")
            panel.putalpha(mask)
            grad_layer = Image.new("RGBA", size, (0, 0, 0, 0))
            grad_layer.paste(panel, (ox, oy))
            layer = Image.alpha_composite(layer, grad_layer)
        else:
            ov = Image.new("RGBA", size, (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle(
                (ox, oy, ox + pw_s - 1, oy + ph_s - 1), radius=radius * ss,
                fill=_rgba(fill, 255))
            layer = Image.alpha_composite(layer, ov)
        if not solid and pw > 6 and ph > 6:
            cw, ch = (pw - 2) * ss, (ph - 2) * ss
            grad = ImageOps.invert(Image.linear_gradient("L").resize((cw, ch), Image.BILINEAR))
            grad = grad.point(lambda v: int(v * 0.11))
            if fade:
                # the seam must be a pure blend of the two panel colours: the sheen
                # (painted one pixel in from the panel edge) is cleared across it so
                # no bright band reappears at the fade
                a0 = max(0, int(round((float(fade[0]) - y - 1) * ss)))
                a1 = min(ch, int(round((float(fade[1]) - y - 1) * ss)))
                if a1 > a0:
                    keep = Image.new("L", (cw, ch), 255)
                    ImageDraw.Draw(keep).rectangle((0, a0, cw, a1 - 1), fill=0)
                    grad = ImageChops.multiply(grad, keep)
            sheen = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
            sheen.putalpha(grad)
            mask = Image.new("L", (cw, ch), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1),
                                                   radius=max(1, radius - 1) * ss, fill=255)
            sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), mask))
            shine = Image.new("RGBA", size, (0, 0, 0, 0))
            shine.paste(sheen, (ox + ss, oy + ss))
            layer = Image.alpha_composite(layer, shine)
        rim = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(rim).rounded_rectangle(
            (ox, oy, ox + pw_s - 1, oy + ph_s - 1), radius=radius * ss,
            outline=_rgba(border, border_alpha), width=(2 if solid else 1) * ss)
        layer = Image.alpha_composite(layer, rim)
        put(layer.resize((pw + 2 * pad, ph + 2 * pad), Image.LANCZOS), x - pad, y - pad)
    return rgba.convert("RGB")


def vinyl_image(size: int, accent: str, panel: str):
    """A crisp little vinyl record (4x supersampled): dark disc, grooves, accent label."""
    from PIL import Image, ImageDraw  # noqa: PLC0415
    s = max(16, int(size))
    big = s * 4
    img = Image.new("RGBA", (big, big), _rgba(panel, 0))
    draw = ImageDraw.Draw(img)
    mid, outer = big // 2, big // 2 - 3
    draw.ellipse((mid - outer, mid - outer, mid + outer, mid + outer), fill=(14, 14, 19, 255))
    draw.ellipse((mid - outer, mid - outer, mid + outer, mid + outer),
                 outline=(52, 52, 66, 255), width=max(2, big // 90))
    for frac, alpha in ((0.92, 80), (0.84, 55), (0.76, 40), (0.68, 30)):
        rr = int(outer * frac)
        draw.ellipse((mid - rr, mid - rr, mid + rr, mid + rr), outline=(120, 120, 140, alpha),
                     width=max(1, big // 160))
    # soft highlight so the disc reads as glossy vinyl, not a flat circle
    draw.arc((mid - outer + 4, mid - outer + 4, mid + outer - 4, mid + outer - 4),
             start=205, end=255, fill=(220, 220, 235, 130), width=max(2, big // 55))
    label = int(outer * 0.36)
    draw.ellipse((mid - label, mid - label, mid + label, mid + label), fill=_rgba(accent, 235))
    hole = max(2, big // 28)
    draw.ellipse((mid - hole, mid - hole, mid + hole, mid + hole), fill=(10, 10, 14, 255))
    return img.resize((s, s), Image.LANCZOS)


HEADER_FONT = "Bahnschrift SemiLight"      # geometric, a touch heavier (option B)
HEADER_SIZE = 11                            # was 13 pt bold
CLOCK_FONT = "Bahnschrift SemiBold"         # modern geometric face for the time, matching the title
CLOCK_GAP = 2                               # px between the time and the date right under it
RING = 24                                   # mic ring diameter (was 20 - a touch bigger)


def pick_family(preferred: str, fallback: str = "Segoe UI") -> str:
    """Use `preferred` if this Windows install actually has it."""
    try:
        return preferred if preferred in tkfont.families() else fallback
    except Exception:  # noqa: BLE001 - font probing is cosmetic
        return fallback


def clip_text_faded(text: str, font: "tkfont.Font", avail: int) -> "tuple[str, bool]":
    """Fit text, forcing a trailing '...' once it reaches the edge of its box.

    Returns (shown, faded). Text that stops comfortably short of the edge is
    returned unchanged with faded=False. Once the last glyph comes within
    TITLE_EDGE_REACH pixels of `avail`, it is cut earlier, padded with "..."
    and kept TITLE_EDGE_PAD pixels clear of the edge; the caller then draws the
    tail with a fade so it never reads as running into the side of the box.
    """
    if not text or avail <= 0:
        return "", False
    if font.measure(text) <= max(0, avail - TITLE_EDGE_REACH):
        return text, False
    limit = max(1, avail - TITLE_EDGE_PAD)
    for cut in range(len(text) - 1, 0, -1):
        candidate = text[:cut].rstrip() + "..."
        if font.measure(candidate) <= limit:
            return candidate, True
    if font.measure("...") <= limit:
        return "...", True
    return "", True


class FadeLabel(tk.Canvas):
    """Single-line label that fades its trailing characters instead of hard-clipping.

    Tk's Label cannot alpha-fade text, so when `fit` decides the text reaches
    the edge it paints each trailing character in a colour blended toward the
    panel background. The widget reports the shown text through cget("text") so
    existing layout checks keep working, and `fit(avail)` re-fits the stored raw
    text whenever the available width changes.
    """

    def __init__(self, master, *, text: str = "", font: "tkfont.Font",
                 fg: str, bg: str, anchor: str = "w", **kw):
        self._font = font if isinstance(font, tkfont.Font) else tkfont.Font(font=font)
        self._fg = fg
        self._bg = bg
        self._anchor = anchor
        self._raw = ""
        self._shown = ""
        self._fade = False
        self._disp_w = 0
        # Tk Label added 6 px of border/pady around its linespace; keeping that
        # height preserves the card's exact layout (120 px card at 100% scale).
        height = max(1, self._font.metrics("linespace") + 6)
        super().__init__(master, bg=bg, highlightthickness=0, bd=0,
                         width=1, height=height, **kw)
        self.bind("<Configure>", lambda _e: self._redraw())
        self.configure(text=text)

    # Tk Label-compatible accessors used by the rest of the GUI/tests.
    def cget(self, key):
        if key == "text":
            return self._shown
        if key == "font":
            return self._font
        if key == "fg":
            return self._fg
        if key == "bg":
            return self._bg
        return super().cget(key)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        if "text" in kw:
            raw = str(kw.pop("text") or "")
            if raw != self._raw or not self._shown and raw:
                self._raw = raw
                self._apply(raw, False)
        redraw = False
        if "fg" in kw:
            self._fg = kw.pop("fg")
            redraw = True
        if "bg" in kw:
            self._bg = kw.pop("bg")
            super().configure(bg=self._bg)
            redraw = True
        if kw:
            result = super().configure(**kw)
        else:
            result = None
        if redraw:
            self._redraw()
        return result

    config = configure

    def fit(self, avail: int) -> str:
        """Fit the raw text into `avail` px; returns the shown string."""
        shown, faded = clip_text_faded(self._raw, self._font, avail)
        self._apply(shown, faded)
        return shown

    def _apply(self, shown: str, faded: bool) -> None:
        width = self._font.measure(shown) if shown else 0
        self._shown = shown
        self._fade = bool(faded and shown)
        self._disp_w = width
        target = max(1, int(round(width)))
        if int(self.cget("width")) != target:
            self.configure(width=target)
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        text = self._shown
        if not text:
            return
        height = max(1, self.winfo_height() or self._font.metrics("linespace") + 6)
        mid = height // 2
        anchor = "w" if self._anchor == "w" else "e"
        width = max(self._disp_w, 1)
        if not self._fade or len(text) <= 1:
            x = 0 if anchor == "w" else width
            self.create_text(x, mid, text=text, font=self._font,
                             fill=self._fg, anchor=anchor)
            return
        total = self._font.measure(text)
        start = 0 if anchor == "w" else max(0, width - total)
        zone = min(TITLE_FADE_PX, max(1, total))
        fade_start = start + total - zone
        for index, char in enumerate(text):
            if char == " ":
                continue
            x0 = start + self._font.measure(text[:index])
            x1 = x0 + self._font.measure(char)
            t = max(0.0, min(1.0, ((x0 + x1) / 2.0 - fade_start) / zone))
            strength = 1.0 - t * (1.0 - TITLE_FADE_MIN)
            fill = blend(self._fg, self._bg, strength)
            self.create_text(x0, mid, text=char, font=self._font,
                             fill=fill, anchor="w")


def sentence_case(text: str) -> str:
    """Capitalise the first letter of a feedback line: "playing X" -> "Playing X".

    Feedback lines are sentences, so they keep sentence case (first word capital,
    the rest as written). Labels, buttons, placeholders and setting names use
    Title Case instead.
    """
    stripped = text.lstrip()
    if not stripped or not stripped[0].islower():
        return text
    lead = text[:len(text) - len(stripped)]
    return lead + stripped[0].upper() + stripped[1:]


class HoldKeyWatch:
    """Push-to-talk detector for whichever key the user picked.

    Tk cannot tell numpad Enter from the main Enter - both arrive as keysym
    "Return" with keycode 13 - so the physical key is watched with a low-level
    keyboard hook: numpad Enter is VK_RETURN with the extended flag set, other
    keys are matched on their virtual-key code alone.

    While the curator is the foreground window the press is swallowed, so it
    records instead of typing. With `foreground_only=False` (the "hold works from
    any app" setting) the key still starts a recording in the background but is
    *not* swallowed elsewhere, so the other app keeps its keystroke.

    The hook runs on its own thread with its own message loop and only ever puts
    "down"/"up" on a queue; Tk is never touched from there.
    """

    VK_RETURN, EXTENDED = 0x0D, 0x01
    DOWN, UP = (0x0100, 0x0104), (0x0101, 0x0105)

    def __init__(self, hwnd: int, events: "queue.Queue", vk: int = VK_RETURN,
                 extended: "bool | None" = True, foreground_only: bool = True):
        self.hwnd = hwnd
        self.events = events
        self.vk = vk
        self.extended = extended         # None = either variant of the key
        self.foreground_only = foreground_only
        self.ok = False
        self.hook = None
        self.thread_id = 0
        self._callback = None            # the hook keeps a pointer: never let it die

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

        # Without argtypes the 64-bit lParam overflows c_int and every key that
        # is passed through throws, which silently breaks the hook.
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                          wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t

        hookproc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int,
                                      wintypes.WPARAM, wintypes.LPARAM)

        def callback(code, wparam, lparam):
            if code >= 0:
                key = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                matches = key.vkCode == self.vk and (
                    self.extended is None
                    or bool(key.flags & self.EXTENDED) == self.extended)
                if matches:
                    foreground = user32.GetForegroundWindow()
                    ours = (foreground == self.hwnd
                            or user32.GetAncestor(foreground, 2) == self.hwnd)
                    if ours:                       # only while we are the active window
                        if wparam in self.DOWN:
                            self.events.put("down")
                        elif wparam in self.UP:
                            self.events.put("up")
                        return 1                   # swallowed: no Enter for the text box
                    if not self.foreground_only:   # global hold: record, don't swallow
                        if wparam in self.DOWN:
                            self.events.put("down")
                        elif wparam in self.UP:
                            self.events.put("up")
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        self._callback = hookproc(callback)
        self.hook = user32.SetWindowsHookExW(13, self._callback, 0, 0)   # WH_KEYBOARD_LL
        self.ok = bool(self.hook)
        if not self.ok:
            return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), 0, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))

    def stop(self) -> None:
        """Unhook and end the hook thread (used when the key is changed)."""
        try:
            import ctypes

            user32 = ctypes.windll.user32
            if self.hook:
                user32.UnhookWindowsHookEx(ctypes.c_void_p(self.hook))
                self.hook = None
            if self.thread_id:
                user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)   # WM_QUIT
                self.thread_id = 0
        except Exception:  # noqa: BLE001 - closing down, nothing to recover
            pass


NumpadWatch = HoldKeyWatch      # old name, kept so nothing else breaks


def fit_geometry(geometry: str) -> "tuple[str, bool]":
    """Clamp a WxH string up to the minimum usable size; says whether it clamped."""
    try:
        width, height = (int(part) for part in str(geometry).lower().split("x", 1))
    except (TypeError, ValueError):
        return f"{MIN_W}x{MIN_H}", True
    fitted = f"{max(width, MIN_W)}x{max(height, MIN_H)}"
    return fitted, fitted != f"{width}x{height}"


def strip_frame(win: tk.Misc) -> bool:
    """Remove the OS title bar and thick frame, keeping the taskbar button.

    overrideredirect() would also remove the taskbar entry, so the styles are
    stripped directly instead: no caption, no resize frame, still minimisable.
    Done once per window: repeating it (the editor is re-placed on every tab
    click) makes Windows recalculate the frame and repaint the whole window.
    Returns True when this call is what stripped the frame.
    """
    if getattr(win, "_frame_stripped", False):
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        # Tk writes its own caption style the first time a window is mapped, so a
        # strip that runs before the window appears is silently undone. Map first.
        win.update_idletasks()
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        GWL_STYLE, WS_CAPTION, WS_THICKFRAME = -16, 0x00C00000, 0x00040000
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, style & ~(WS_CAPTION | WS_THICKFRAME))
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0020 | 0x0001 | 0x0004)
        win._frame_stripped = True      # noqa: SLF001 - marker on our own Tk window
        return True
    except Exception:  # noqa: BLE001 - borderless is cosmetic
        return False


def set_app_id() -> None:
    """Give the process its own taskbar identity (see APP_ID)."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # noqa: BLE001 - icon grouping is cosmetic
        pass


def set_window_icon(root: tk.Tk) -> None:
    """Give the window the Curator icon (taskbar button + Alt-Tab).

    `iconbitmap(default=...)` alone sets nothing on the window itself - measured
    with WM_GETICON, which stayed 0 until the plain form was called. The default
    form then covers the Toplevel panels (Commands, Theme, Settings).

    Call this AFTER place(): iconbitmap maps the window, and Tk then treats a
    later geometry() as frame-inclusive (500x284 became 484x245).
    """
    icon = sc.HERE / "branding" / "curator.ico"
    try:
        root.iconbitmap(str(icon))
        root.iconbitmap(default=str(icon))
    except (tk.TclError, OSError):
        pass


def move_window(win: tk.Misc, x: int, y: int) -> None:
    """Move a borderless window without letting Windows copy its old pixels."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0100)   # NOSIZE|NOZORDER|NOCOPYBITS
    except Exception:  # noqa: BLE001
        win.geometry(f"+{x}+{y}")


def attach_drag(win: tk.Misc, *widgets) -> None:
    """Let a borderless window be dragged by its header widgets."""
    state = {"offset": None}

    def start(event) -> None:
        state["offset"] = (event.x_root - win.winfo_rootx(), event.y_root - win.winfo_rooty())

    def move(event) -> None:
        offset = state["offset"]
        if offset:
            move_window(win, event.x_root - offset[0], event.y_root - offset[1])

    def end(_event=None) -> None:
        state["offset"] = None

    for widget in widgets:
        widget.configure(cursor="fleur")
        widget.bind("<Button-1>", start)
        widget.bind("<B1-Motion>", move)
        widget.bind("<ButtonRelease-1>", end)


def virtual_screen() -> "tuple[int, int, int, int]":
    """(x, y, width, height) of the whole desktop, so a second monitor counts."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
                user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))
    except Exception:  # noqa: BLE001
        return (0, 0, 1920, 1080)


def panel_beside(anchor: tk.Misc, width: int, height: int,
                 prefer: str = "right", align: str = "center") -> "tuple[int, int]":
    """Top-left corner for a panel that hugs `anchor` without ever covering it.

    The panel stands `gap` px off the anchor. `align="center"` centres it on
    the anchor vertically (not on the screen), so it stays level with the
    curator wherever the curator sits; `align="top"` lines its top edge up with
    the anchor's top edge - the Appearance editor uses that because each tab is
    a different height and centring made it jump up and down per tab, never in
    line with the curator. If the preferred side would run off the desktop the
    other side is used; if neither fits - only when the panel is wider than the
    whole desktop - it is clamped into the screen.
    """
    gap = 10
    vx, vy, vw, vh = virtual_screen()
    ax, ay = anchor.winfo_rootx(), anchor.winfo_rooty()
    aw, ah = anchor.winfo_width(), anchor.winfo_height()
    right, left = ax + aw + gap, ax - gap - width
    order = (right, left) if prefer == "right" else (left, right)
    x = next((edge for edge in order
              if edge >= vx + 8 and edge + width <= vx + vw - 8), None)
    if x is None:                          # no room either side: stay on screen
        x = max(vx + 8, min(order[0], vx + vw - width - 8))
    if align == "top":
        y = ay                             # in line with the curator's top edge
    else:
        y = ay + (ah - height) // 2        # level with the curator
    y = max(vy + 8, min(y, vy + vh - height - 60))
    return x, y


def panel_place(window: tk.Misc, width: int, height: int, side: str = "left",
                anchor: "tk.Misc | None" = None, align: str = "center") -> None:
    """Park a secondary window beside the curator, or on a screen half.

    With `anchor` the panel hugs that window - `gap` px away and centred on it
    vertically (or top-aligned with `align="top"`) - so it is close to the
    curator and never covers it. Without an anchor it falls back to the old
    quarter/three-quarter screen split.
    """
    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight() - 70      # keep the taskbar visible
    width = max(200, min(int(width), screen_w - 16))
    height = max(150, min(int(height), screen_h))
    if anchor is not None and anchor.winfo_exists():
        x, y = panel_beside(anchor, width, height, side, align)
    else:
        centre = screen_w * (0.25 if side == "left" else 0.75)
        x = int(centre - width / 2)
        x = max(8, min(x, screen_w - width - 8))
        y = max(8, (screen_h - height) // 2)
    try:
        if window_rect(window) == (x, y, width, height):
            # already exactly there (the editor re-places on every tab click):
            # re-issuing geometry() alone cost 40-90 ms of full-window repaint
            return
    except Exception:  # noqa: BLE001 - not mapped yet: fall through and place it
        pass
    window.geometry(f"{width}x{height}+{x}+{y}")
    window.update_idletasks()          # maps the panel and lets Tk write its own style
    strip_frame(window)                # then drop the caption: panels are borderless too
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(int(window.winfo_id())) or int(window.winfo_id())
        user32.SetWindowPos(hwnd, 0, x, y, width, height, 0x0004)
    except Exception:  # noqa: BLE001
        pass


def place(window: tk.Misc, geometry: str, bias: float = 0.5, position: str = "center",
          last=None):
    """Resize the window to `WxH` and put it at `position` on the primary screen.

    position: center | top-left | top-right | bottom-left | bottom-right | last.
    `last` is an optional (x, y) used by "last" (falls back to centre when
    unset). Returns the (x, y, width, height) it applied so the borderless path
    can re-issue the same size through Win32.
    """
    try:
        width, height = (int(part) for part in str(geometry).lower().split("x", 1))
    except (TypeError, ValueError):
        window.geometry(str(geometry))
        return None
    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight() - 70      # keep the taskbar visible
    width = max(MIN_W, min(width, screen_w - 16))
    height = max(MIN_H, min(height, screen_h - 16))
    pos = str(position or "center")
    if pos == "last":
        if last and int(last[0]) >= 0 and int(last[1]) >= 0:
            x = max(0, min(int(last[0]), max(0, screen_w - width)))
            y = max(0, min(int(last[1]), max(0, screen_h - height)))
        else:
            pos = "center"
    if pos == "center":
        x = max(0, (screen_w - width) // 2)
        y = max(0, int((screen_h - height) * bias))
        if BORDERLESS:
            # the frame is gone, so drop the window to keep the content where it was
            y = min(y + CHROME_DROP, max(0, screen_h - height))
    elif pos in ("top-left", "top-right", "bottom-left", "bottom-right"):
        margin = 24
        x = margin if pos.endswith("left") else screen_w - width - margin
        y = margin if pos.startswith("top") else screen_h - height - margin
        x = max(0, min(x, max(0, screen_w - width)))
        y = max(0, min(y, max(0, screen_h - height)))
    window.geometry(f"{width}x{height}+{x}+{y}")
    if BORDERLESS:
        # Tk re-issues a move/resize with the frame metrics it remembers, and this
        # window no longer has a frame - every place() used to add ~16 px of width.
        # Set the exact rect through Win32 so the size really is what was asked.
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(int(window.winfo_id())) or int(window.winfo_id())
            # Tk applies its own geometry on the next idle pass, with the frame it
            # still remembers - so let it land first, then correct the rect.
            window.update_idletasks()
            user32.SetWindowPos(hwnd, 0, x, y, width, height, 0x0004)   # NOZORDER
        except Exception:  # noqa: BLE001 - not mapped yet, or no Win32
            pass
    return x, y, width, height


def window_rect(win: tk.Misc) -> "tuple[int, int, int, int]":
    """Real on-screen (x, y, width, height) of a Tk window.

    Header drags go straight through Win32, so Tk's own idea of where the window
    sits can lag; the log expansion sizes and places itself from what Windows
    reports, and falls back to Tk when Win32 is not available.
    """
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:  # noqa: BLE001 - no Win32: fall back to Tk's view
        pass
    return win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()


def work_area(win: tk.Misc) -> "tuple[int, int, int, int]":
    """Usable desktop rectangle (left, top, right, bottom) on win's monitor."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD),
                        ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        monitor = user32.MonitorFromWindow(hwnd, 2)       # MONITOR_DEFAULTTONEAREST
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom
    except Exception:  # noqa: BLE001 - fall back to place()'s own rule
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight() - 70


def set_window_rect(win: tk.Misc, x: int, y: int, width: int, height: int) -> None:
    """Put a borderless window on an exact rectangle (same Win32 fix-up as place())."""
    win.geometry(f"{width}x{height}+{x}+{y}")
    if not BORDERLESS:
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        win.update_idletasks()
        user32.SetWindowPos(hwnd, 0, x, y, width, height, 0x0004)   # NOZORDER
    except Exception:  # noqa: BLE001 - not mapped yet, or no Win32
        pass


NOISE_MARKERS = (
    "exception", "error", "categoryinfo", "fullyqualifiederrorid", "at line:",
    "param(", "powershell", "copyright (c)", "cannot ", "does not exist",
    "-file position", "-file parameter", "missing an argument",
)


def plausible_speech(line: str) -> bool:
    """Reject the diagnostics that the listener merges into its stdout.

    The listener runs with stderr piped into stdout so real failures surface, but
    that also makes PowerShell banners, file paths and error text look exactly
    like a recognised phrase - they used to land in the transcript *and* the
    command history, which is what made the app look broken with no headset on.
    """
    text = " ".join(str(line).split())
    if not text or len(text) > 90:
        return False
    low = text.lower()
    if any(marker in low for marker in NOISE_MARKERS):
        return False
    return "\\" not in text          # a file path is never a spoken command


def save_appearance(data: dict) -> None:
    try:
        APPEARANCE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


class CuratorApp:
    def __init__(self, root: tk.Tk, headless: bool = False):
        self.root = root
        self.headless = bool(headless)     # tray-only: the window never appears
        self._tray = None                  # the pystray icon, in headless mode
        self._quitted = False
        if self.headless:
            root.withdraw()                # before anything could map it
        self.session = sc.Session(sc.load_config())
        self.events: "queue.Queue" = queue.Queue()
        self.control = sc.HERE / "snapshots" / "voice.control"
        self.proc = None
        self.listening = False
        self._connecting = False     # listener being built off-thread
        self.pending = None          # destructive action awaiting confirmation

        self._user_idled = False
        self._mic_off = False        # listener failed or died: drives the mute indicator
        self._mic_retries = 0        # bounded auto-recovery attempts for a dead mic
        self._last_mic_error = ""
        self._connect_failed_at = 0.0
        self.history: list = []      # this session's commands, oldest first
        self.hist_pos = 0
        self.feed: list = []         # merged command + feedback rows, newest last
        self._dot_peak = 600         # auto-gain reference for the mic ring
        self.art_url = None
        self.art_source = None       # url of the cover currently on screen
        self._track_uri = ""         # uri of the playing track: the open.spotify.com link-back
        self.art_img = None
        self.editor = None           # the Appearance Toplevel, if open
        self._log_expanded = False   # Log button: merged list shows FEED_EXPANDED rows
        self._debug_on = False       # Debug button: live debug capture + window on/off
        self._debug_win = None       # the Debug Toplevel, if open
        self._debug_text = None      # its Text widget, if open
        self._debug_tail: deque = deque(maxlen=DEBUG_HISTORY)   # last lines, for redraws
        self._debug_pending: list = []          # lines not drawn in the window yet
        self._debug_lock = threading.Lock()
        self._debug_beat = 0.0       # monotonic: last countdown / heartbeat line
        self._debug_level_at = 0.0   # monotonic: last over-threshold mic line
        self._next_debug_key = None  # last up-next shown in the debug log
        self._collapsed_rect = None  # window rectangle the expanded log was grown from
        self.commands_win = None     # the Commands reference Toplevel, if open
        self.settings_win = None     # the Settings Toplevel, if open
        self.shortcuts_win = None    # the Shortcuts reference Toplevel, if open
        self._editor_flash = False
        self._progress_pct = 0.0
        self._now_title = "nothing playing"
        self._now_artist = ""
        self._next_title = ""
        self._next_artist = ""
        self._fit_pending = False
        self._holding = False        # push-to-talk key is down
        self._undo: list = []        # recent actions {kind, ...}, newest last (UNDO_STEPS)
        self._undo_lock = threading.Lock()
        self._cancel_on_play: set = set()   # queued URIs an `undo` removed: skip when they start
        self._skip_guard: set = set()       # URIs skipped by undo - never logged as a user skip
        self._volume = 50            # last volume % the poller saw (for undo)
        self._repeat_state = "off"   # last repeat state the poller saw (for undo)
        self._shuffle_state = False  # last shuffle state the poller saw (for undo)
        self._allow_prev = True      # Spotify's disallows for the current context
        self._allow_next = True
        self._voice_on = True        # listening hands-free for a wake phrase (Mic)
        self._wake = False           # hands-free input window open? (wake phrase heard)
        self._wake_announced = False # True once "Loop Opened" was written for this loop
        self._listen_until = 0.0     # monotonic deadline; each heard request pushes it out
        self._voice_threshold = int(self.session.config.get("voice_threshold", 900))
        self._voice_lock = threading.Lock()   # one listener at a time, always
        self._feed_last = 0.0        # anti-spam clock for repeated identical rows
        self._track_history: list = []   # (uri, title) recently seen, for prev/replay
        self._from_hold_at = 0.0     # push-to-talk bypasses the catchphrase
        self._wake_clip_at = 0.0     # monotonic time the wake clip landed (debug timing)
        self._track_state = None     # last seen track, for skip tracking
        self._mic_ready = False      # listener has announced it is polling
        self._hold_pending = False   # key pressed before the listener was ready
        self._keys: "queue.Queue" = queue.Queue()
        self._numpad = None          # the numpad-Enter hook, if it installed
        self._total_ms = 0           # countdown state, refreshed by every poll
        self._progress_ms = 0
        self._playing = False
        self._synced = time.monotonic()
        self._queue_at = 0.0         # last /me/player/queue fetch
        self._queue_dirty = 0.0      # re-fetch the queue every poll until this time
        self._poll_now = threading.Event()   # wake the poller after a command
        self._fast_until = time.monotonic() + POLL_FAST_WINDOW   # launch starts fast
        # No card on screen: minimised (updated by _sync_visibility on the Tk
        # thread) or tray-only (never visible). Read from the poller thread.
        self._hidden = self.headless
        self._queue_track = None
        self._next_art_url = None
        self.next_art_img = None
        # --- theme overhaul state
        self._editor_pending = None      # unsaved Appearance edits while the panel is open
        self._editor_tab = "theme"       # active Appearance tab
        self._editor_warning = ""
        self._editor_ui = None           # editor chrome + cached tab frames (see _editor_body)
        self._editor_preview = False     # "Preview changes live" checkbox (this session)
        self._preview_after = None       # scheduled live-preview redraw (after id)
        self._preview_live = False       # window currently shows an unsaved preview
        self._hc_restore = "nebula"      # preset to return to when High contrast is unticked
        self._art_colors: list = []      # glow colours extracted from the album art
        self._stage_cache: dict = {}     # rendered window images by key
        self._stage_after = None
        self._stage_size = (0, 0)
        self._stage_key_now = None
        self._bg_photo = None
        self._bg_item = None
        self._motion_photos: list = []
        self._motion_index = 0
        self._motion_after = None
        self._motion_key = None
        self._motion_pending_key = None
        self._motion_fps = 15
        self._vinyl_img = None
        self._clock_after = None
        self._clock_cache = None
        self._fade_pending = False       # log bottom fade: one queued idle apply
        self._fade_tag_names: list = []  # per-colour fade shades, rebuilt with the theme

        self.theme = load_appearance()
        root.title("Curator")
        root.configure(bg=BG)
        if not self.headless:
            # Nothing is shown until the first full frame exists. While withdrawn
            # (and transparent, should Tk map the window on its own) the OS never
            # paints a default-sized white frame: _reveal() shows the finished
            # window borderless at its final size and fades it in.
            try:
                root.attributes("-alpha", 0.0)
            except tk.TclError:
                pass
            root.withdraw()
            place(root, WINDOW, position=self.theme.get("position", "center"),
                  last=(self.theme.get("last_x", -1), self.theme.get("last_y", -1)))
            root.minsize(MIN_W, MIN_H)
        try:
            root.attributes("-topmost", bool(self.theme.get("always_on_top")))
        except Exception:  # noqa: BLE001 - topmost is cosmetic
            pass
        # pack() would otherwise grow the window back to its content's requested
        # size; the compact window is sized from appearance.json and stays there.
        root.pack_propagate(False)
        if not self.headless:
            set_window_icon(root)     # taskbar + Alt-Tab icon (after place, see above)
        self._status_text = ("", MUTED)     # no listening label any more

        self._build()
        root.bind("<Configure>", self._on_root_configure, add="+")
        root.protocol("WM_DELETE_WINDOW", self.quit)
        sc.preload_local_stt(self.session.config)   # avoid a slow first command
        self.start_voice()
        self._cmd_queue: "queue.Queue[str]" = queue.Queue()
        threading.Thread(target=self._command_worker, daemon=True).start()
        threading.Thread(target=self.poll_player, daemon=True).start()
        # 15k library titles normalized once in the background: the first
        # "play [SONG]" then searches in ~30 ms instead of ~300-750 ms.
        threading.Thread(target=sc.warm_collection_index, daemon=True).start()
        root.after(PUMP_MS, self.pump)
        root.after(500, self._tick_progress)
        root.after(900, self._tick_mic)
        root.after(250, self._debug_on_startup)     # Settings > Debug on Startup
        root.after(300, self._start_numpad_watch)   # needs a mapped window handle
        self._pump_after = root.after(20, self._pump_keys)
        if not self.headless:
            self._reveal()                          # borderless, centred, fading in
        if self.headless:
            self._start_tray()                      # the only UI: tray icon + Exit
        if self.session.config.get("auto_update"):
            threading.Thread(target=self._auto_update, daemon=True).start()

    # ---------------------------------------------------------------- layout
    def _build(self) -> None:
        # --- backdrop layer: created FIRST so every packed widget sits above it
        self.bg_canvas = tk.Canvas(self.root, bg=BG, highlightthickness=0, bd=0)
        self.bg_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self._bg_photo = None
        self._bg_item = None
        self._motion_photos = []
        self._motion_index = 0
        self._motion_after = None
        self._motion_key = None
        self._motion_pending_key = None

        # --- header: clock callout top-left, title centred, ring + window buttons right
        # One box height for every toolbar button, and the header's M button too.
        tool_h = (22 if LARGER_BUTTONS else IconButton.HEIGHT) + 2
        header_btn_h = tool_h
        tfont, dfont = self._clock_fonts()
        try:                       # a large clock + text scale may need more than 40 px
            head_h = max(40, tkfont.Font(font=tfont).metrics("linespace")
                         + tkfont.Font(font=dfont).metrics("linespace") + CLOCK_GAP + 8)
        except tk.TclError:
            head_h = 40
        head = tk.Frame(self.root, bg=HEADER_BG, height=head_h)
        head.pack(fill="x")
        head.pack_propagate(False)
        self.head = head
        self.clock_box = tk.Frame(head, bg=HEADER_BG)
        self.clock_box.pack(side="left", padx=(14, 0))
        # bd=0 / pady=0: the labels hug their text, so the time sits right above
        # the date instead of floating on invisible label padding.
        self.clock_label = tk.Label(self.clock_box, text="", bg=HEADER_BG, fg=FG,
                                    anchor="w", font=tfont, bd=0, padx=0, pady=0,
                                    highlightthickness=0)
        self.clock_label.pack(anchor="w")
        self.date_label = tk.Label(self.clock_box, text="", bg=HEADER_BG, fg=MUTED,
                                   anchor="w", font=dfont, bd=0, padx=0, pady=0,
                                   highlightthickness=0)
        self.date_label.pack(anchor="w", pady=(CLOCK_GAP, 0))

        # Volume beside the clock: the M button mutes / unmutes, the XX% readout
        # follows the device volume the poller reports. The row is centred in
        # the header band (pack expand), so it lines up with the clock at any
        # clock size. Not a drag handle: only the clock/title widgets are bound.
        self.vol_box = tk.Frame(head, bg=HEADER_BG)
        self.vol_box.pack(side="left", fill="y", padx=(12, 0))
        vol_row = tk.Frame(self.vol_box, bg=HEADER_BG)
        vol_row.pack(expand=True)          # centred vertically in the header band
        self.vol_row = vol_row
        self.vol_btn = flat_button(vol_row, "M", command=self.toggle_mute, width=2,
                                   fg=MUTED, box=header_btn_h)
        self.vol_btn._edge_frame.configure(width=header_btn_h)   # square: M box == h
        self.vol_label = tk.Label(vol_row, text="", bg=HEADER_BG, fg=MUTED, font=fs(9),
                                  bd=0, padx=0, pady=0, highlightthickness=0, width=4,
                                  anchor="w")
        self.vol_label.pack(side="left", padx=(6, 0))
        self._volume_ui_state = None       # fresh widgets: repaint even if the value matches

        # Centred on the header rather than packed left: place() ignores the
        # widgets queued on the right, so the title sits on the window's midline.
        title_label = tk.Label(head, text="Curator", bg=HEADER_BG, fg=FG,
                               font=(pick_family(HEADER_FONT), HEADER_SIZE))
        title_label.place(relx=0.5, rely=0.5, anchor="center")
        self.title_label = title_label
        # Borderless means no OS buttons, so the header carries them: close, then
        # minimise, then the mic ring, then the status word. Frameless and
        # softened towards the header colour: subtle, until hovered.
        chip_button(head, "\u2715", fg=blend(ERR, HEADER_BG, 0.80), hot_fg="#ff9fb0",
                    command=self.quit, width=2)
        chip_button(head, "\u2013", fg=blend(MUTED, HEADER_BG, 0.72), hot_fg=FG,
                    command=self.minimize, width=2)
        # mic indicator: red ring that fills as sound arrives; it stands in for the
        # word "listening". A fresh canvas is empty, so drop the cached ring key -
        # otherwise a rebuild (theme Apply) with an idle ring is skipped as
        # "unchanged" and the ring vanishes until the next sound redraws it.
        self._dot_key = None
        self.dot = tk.Canvas(head, width=RING, height=RING, bg=HEADER_BG, highlightthickness=0)
        self.dot.pack(side="right", padx=(6, 8))
        self._draw_dot(0)             # always on screen from the first frame
        self.status = tk.Label(head, text="", bg=HEADER_BG, fg=MUTED, font=fs(9))
        self.status.pack(side="right", padx=(0, 4))
        for widget in (head, title_label, self.clock_label, self.date_label):
            widget.configure(cursor="fleur")
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

        card = tk.Frame(self.root, bg=PANEL)
        # 18 px above the card: the card panel reaches 8 px above the card, so its
        # top edge sits a clear 10 px below the header instead of touching it.
        # The card holds ONLY the player: it ends where the progress bar ends
        # (plus the panel's own 8 px), and the toolbar is a separate bar below.
        card.pack(fill="x", padx=22, pady=(18, 0))
        self.card = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="x", padx=10, pady=(8, 0))
        # Exact pixel box for the cover: a text-unit width/height would leave dead
        # bands around the image and clamp it. pack_propagate keeps it square. Its
        # size is set further down so it spans title-top to bar-bottom exactly.
        holder = tk.Frame(body, bg=PANEL, width=ART_SIZE, height=ART_SIZE)
        holder.pack(side="left", padx=(0, 10))
        holder.pack_propagate(False)
        self.art_holder = holder
        self.art = tk.Label(holder, bg=PANEL, text="\u266a", fg=MUTED, bd=0,
                            font=fs(max(14, ART_SIZE // 4)))
        self.art.pack(fill="both", expand=True)
        # Clicking the cover is the link back to the playing track on Spotify.
        self.art.configure(cursor="hand2")
        self.art.bind("<Button-1>", self.open_current_on_spotify)

        # Vinyl deck (Player tab): a static record peeks out beside the cover.
        self.vinyl_holder = None
        self.vinyl_canvas = None
        if self.theme.get("vinyl"):
            self.vinyl_holder = tk.Frame(body, bg=PANEL, width=ART_SIZE, height=ART_SIZE)
            self.vinyl_holder.pack(side="left", padx=(0, 10))
            self.vinyl_holder.pack_propagate(False)
            self.vinyl_canvas = tk.Canvas(self.vinyl_holder, bg=PANEL, highlightthickness=0, bd=0)
            self.vinyl_canvas.pack(fill="both", expand=True)

        right = tk.Frame(body, bg=PANEL)
        right.pack(side="left", fill="both", expand=True)
        upper = tk.Frame(right, bg=PANEL)
        upper.pack(fill="x")
        # Real font objects: the card titles are fitted in pixels and faded per
        # character, so their metrics have to be measurable, not just a size tuple.
        self._track_font = tkfont.Font(font=fs(13, "bold"))
        self._artist_font = tkfont.Font(font=fs(9))
        self._next_font = tkfont.Font(font=fs(9))
        self._next_artist_font = tkfont.Font(font=fs(8))
        # Up next sits ABOVE the bar, far right, so the bar itself can run the
        # full width of the card underneath it.
        nxt = tk.Frame(upper, bg=PANEL)
        nxt.pack(side="right")
        self.next_block = nxt
        # The caption carries the queue position: "Up Next... [1/2]" is the first
        # of two queued songs. Kept as an attribute so update_next can rewrite it.
        self.next_caption = tk.Label(nxt, text="Up Next...", bg=PANEL,
                                     fg=blend(MUTED, PANEL, 0.8), font=fs(7))
        self.next_caption.pack(anchor="e")
        line = tk.Frame(nxt, bg=PANEL)
        line.pack(anchor="e")
        # Name over artist, so the preview has room to say who it is - the text
        # block takes whatever the card can spare to the left of the cover.
        words = tk.Frame(line, bg=PANEL)
        words.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.next_title = FadeLabel(words, text="", font=self._next_font,
                                    fg=blend(MUTED, PANEL, 0.94), bg=PANEL, anchor="e")
        self.next_title.pack(anchor="e")
        self.next_artist = FadeLabel(words, text="", font=self._next_artist_font,
                                     fg=blend(MUTED, PANEL, 0.72), bg=PANEL, anchor="e")
        self.next_artist.pack(anchor="e")
        nxt_holder = tk.Frame(line, bg=PANEL, width=NEXT_ART, height=NEXT_ART)
        nxt_holder.pack(side="right")
        nxt_holder.pack_propagate(False)
        self.next_art_holder = nxt_holder
        self.next_art = tk.Label(nxt_holder, bg=PANEL, text="", bd=0)
        self.next_art.pack(fill="both", expand=True)

        info = tk.Frame(upper, bg=PANEL)
        info.pack(side="left", fill="both", expand=True, pady=(2, 0))
        row = tk.Frame(info, bg=PANEL)
        row.pack(fill="x")
        self.track = FadeLabel(row, text=NO_TRACK_TITLE, font=self._track_font,
                               fg=FG, bg=PANEL, anchor="w")
        self.track.pack(side="left")
        self.artist = FadeLabel(info, text="", font=self._artist_font,
                                fg=MUTED, bg=PANEL, anchor="w")
        self.artist.pack(anchor="w")
        self.right = right

        # White bar on a quiet track, with a black playhead carrying the current
        # time and the total length printed at the far right.
        self.progress = tk.Canvas(right, height=BAR_H, bg=PANEL, highlightthickness=0)
        self.progress.pack(fill="x", pady=(3, 0))
        self.progress.bind("<Configure>", lambda e: self._draw_progress())
        self._time_font = tkfont.Font(family="Segoe UI",
                                      size=max(7, int(round(7.5 * TEXT_SCALE / 100.0))))

        # The cover spans title-top to bar-bottom: measure the stacked rows and
        # square the art to them, so the three edges line up on any font size.
        self.root.update_idletasks()
        self._art_px = max(24, upper.winfo_reqheight() + 3 + BAR_H)
        holder.configure(width=self._art_px, height=self._art_px)
        self._draw_vinyl(self._art_px)

        # Toolbar: its own bar BELOW the player card (never inside it, never
        # touching it): Cmds, Theme, cog (Settings), Debug, Log on the left;
        # back / play-pause / next / Mic on the right.
        # The outer frame spans the card/log column so its panel lines up with
        # theirs; the inner row keeps the 10 px inset the card's body has.
        tools = tk.Frame(self.root, bg=PANEL)
        tools.pack(fill="x", padx=22, pady=(TOOLBAR_GAP_TOP, 0))
        self.tools = tools
        tools_row = tk.Frame(tools, bg=PANEL)
        tools_row.pack(fill="x", padx=10)
        self.tools_row = tools_row
        # Every button in the row shares one outer box height, and the gaps are
        # the same 5 px everywhere. The IconButton canvases are 26x18 inside a
        # 1 px highlight ring -> 20 px, so the text buttons are pinned to 20 px
        # too: tops and bottoms line up right across the row. (tool_h is set at
        # the top of _build: the header's M button uses the same height.)
        gap = 5
        cmds_btn = flat_button(tools_row, "Cmds", command=self.open_commands, fg=ACCENT2,
                               padx=(0, 0), box=tool_h)
        self.theme_btn = flat_button(tools_row, "Theme", command=self.open_editor, fg=ACCENT,
                                     padx=(gap, 0), box=tool_h)
        # Settings: the cog takes the Setup button's place, drawn like the
        # transport icons (IconButton) instead of a text face.
        self.cog_btn = IconButton(tools_row, "cog", self.open_settings)
        self.cog_btn.pack(side="left", padx=(gap, 0))
        # Debug: the live debug log, right before Log. Click again to hide it and
        # stop recording; Settings > Debug on Startup opens it on every launch.
        self.debug_btn = flat_button(tools_row, "Debug", command=self.toggle_debug,
                                     fg=ACCENT2, padx=(gap, 0), box=tool_h)
        self._sync_debug_btn()
        # Log: expands the merged list to up to FEED_EXPANDED rows (99).
        self.log_btn = flat_button(tools_row, "Log", command=self.toggle_log, fg=ACCENT2,
                                   width=4, padx=(gap, 0), box=tool_h)
        self._sync_log_btn()
        # Right cluster, in the player's own order: shuffle, back, play/pause,
        # next, repeat, then Mic at the far right. Shuffle and repeat are the
        # toggle icons: dim when off, accent when on (repeat-one shows a 1).
        transport = tk.Frame(tools_row, bg=PANEL)
        transport.pack(side="right")
        self.shuffle_btn = IconButton(transport, "shuffle", self.toggle_shuffle,
                                      lit=self._shuffle_state)
        self.shuffle_btn.pack(side="left", padx=(0, gap))
        self.prev_btn = IconButton(transport, "prev", lambda: self.playback("prev"))
        self.prev_btn.pack(side="left", padx=(0, gap))
        self.play_btn = IconButton(transport, "play", self.toggle_playing)
        self.play_btn.pack(side="left", padx=(0, gap))
        self.next_btn = IconButton(transport, "next", lambda: self.playback("next"))
        self.next_btn.pack(side="left", padx=(0, gap))
        self.repeat_btn = IconButton(transport, "repeat", self.cycle_repeat,
                                     lit=self._repeat_state != "off")
        self.repeat_btn.pack(side="left")
        self.mic_btn = flat_button(transport, "Mic", command=self.toggle_mic, width=4,
                                   fg=ACCENT2 if self._voice_on else WARN, padx=(gap, 0),
                                   box=tool_h)
        if EXTENDED_TOOLTIPS:
            Tooltip(cmds_btn, "Every command Curator understands (also: say or type 'commands')")
            Tooltip(self.theme_btn, "Appearance: Theme, Background, Player, General and "
                                    "Accessibility settings")
            Tooltip(self.cog_btn, "Setup: microphone, hold key, activation phrases, speech "
                                   "model and startup options")
            Tooltip(self.debug_btn, "Show the live debug log - what Curator is doing right "
                                    "now, line by line. Click again to hide it and stop recording")
            Tooltip(self.log_btn, "Expand the log to up to 99 entries - click again to collapse")
            Tooltip(self.shuffle_btn, "Shuffle: on / off - lit in the accent colour while "
                                      "Spotify is shuffling")
            Tooltip(self.prev_btn, "Back - replays the earlier song when Spotify would "
                                   "refuse to skip back")
            Tooltip(self.play_btn, "Play / pause - acts on the opposite of the icon shown")
            Tooltip(self.next_btn, "Next - skips queued songs first, otherwise continues "
                                   "Spotify's own order")
            Tooltip(self.repeat_btn, "Repeat: off > all (context) > one (track, shows a 1) - "
                                     "click to cycle")
            Tooltip(self.mic_btn, wake_tooltip())
            Tooltip(self.vol_btn, "Mute / unmute the player - restores the last volume "
                                  "when unmuted")
            Tooltip(self.vol_label, "Current Spotify volume on the active device")
        self._sync_play_btn()
        self._sync_transport()
        self._sync_mic_btn()

        # Pack the fixed-height pieces BEFORE the expanding transcript: in Tk the
        # first packed widget gets its space first, so an expand=True text box
        # packed early starves everything after it.
        entry_row = tk.Frame(self.root, bg=ENTRY_BG)
        entry_row.pack(side="bottom", fill="x", padx=20, pady=(2, 10))
        self.entry_row = entry_row
        prompt = tk.Label(entry_row, text="\u203a", bg=ENTRY_BG, fg=ACCENT, anchor="center",
                          font=("Consolas", max(11, int(round(12 * TEXT_SCALE / 100.0)))))
        prompt.pack(side="left", fill="y", padx=(10, 6))    # centred on the input's height
        self.entry = tk.Entry(entry_row, bg=ENTRY_BG, fg=FG, insertbackground=ACCENT,
                              relief="flat", highlightthickness=0,
                              font=("Consolas", max(8, int(round(FONT_SIZE * TEXT_SCALE / 100.0)))))
        self.entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 10))
        self.entry.bind("<Return>", self.submit_typed)
        self.entry.bind("<Up>", self.history_back)
        self.entry.bind("<Down>", self.history_forward)
        self.entry.focus_set()
        # Enter works from anywhere in the window, so a stolen focus (device toast,
        # alt-tab, clicking the transcript) never makes typing look broken.
        self.root.bind("<Return>", self.submit_typed)
        self.root.bind("<Button-1>", lambda _e: self.entry.focus_set(), add="+")
        self.root.bind("<FocusIn>", self._focus_entry)
        self.root.after(180, self._go_borderless)
        self.root.bind("<FocusOut>", self._focus_out)
        self.entry.bind("<KeyPress>", self._entry_key)

        # One merged activity box: commands and their feedback share a single
        # list inside the rounded log panel.
        log_wrap = tk.Frame(self.root, bg=LOG_BG)
        # TOOLBAR_GAP_BOTTOM px below the toolbar row: its panel reaches 8 px
        # below the row and the merged shell 8 px above the log, leaving an even
        # 8 px gap between the toolbar panel and the log shell. The space comes
        # out of the log's spare height - the window keeps its size.
        log_wrap.pack(fill="both", expand=True, padx=22, pady=(TOOLBAR_GAP_BOTTOM, 4))
        self.log_wrap = log_wrap
        self.log = tk.Text(log_wrap, height=LOG_ROWS, width=1, bg=LOG_BG, fg=FG, relief="flat",
                           font=("Consolas", max(7, int(round((FONT_SIZE - 1) * TEXT_SCALE / 100.0)))),
                           wrap="word", padx=10, pady=7, bd=0, highlightthickness=0,
                           selectbackground=PANEL2, selectforeground=FG,
                           exportselection=False, takefocus=0, cursor="arrow")
        self.log.pack(fill="both", expand=True)
        self._log_font = tkfont.Font(font=self.log.cget("font"))   # row height for Log expand
        self.log.tag_configure("heard", foreground=MUTED)
        self.log.tag_configure("cmd", foreground=ACCENT)
        self.log.tag_configure("muted", foreground=MUTED)
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("err", foreground=ERR)
        self.log.tag_configure("info", foreground=ACCENT)
        self.log.tag_configure("warn", foreground=WARN)
        self._build_fade_tags()
        self.log.configure(state="disabled")
        self.log.bind("<MouseWheel>", self._log_wheel)   # scroll back through results
        self.log.bind("<Configure>", lambda _e: self._apply_log_fade(), add="+")
        self._render_feed()
        self._fit_soon()              # a theme rebuild can change the card width
        # First paint of the backdrop + rounded panels, then the clock callout.
        self.root.update_idletasks()
        self._refresh_stage()
        self._start_clock()
        self._apply_log_rows()
        self._apply_log_fade()

    # ------------------------------------------------------ backdrop & clock
    def _draw_vinyl(self, px: int) -> None:
        """Paint the optional static vinyl record beside the cover (Player tab)."""
        if getattr(self, "vinyl_canvas", None) is None:
            return
        try:
            from PIL import ImageTk
            size = max(24, int(px))
            self._vinyl_img = ImageTk.PhotoImage(vinyl_image(size, ACCENT, PANEL),
                                                 master=self.root)
            self.vinyl_holder.configure(width=size, height=size)
            self.vinyl_canvas.configure(width=size, height=size)
            self.vinyl_canvas.delete("all")
            self.vinyl_canvas.create_image(size // 2, size // 2, image=self._vinyl_img)
        except Exception:  # noqa: BLE001 - the disc is cosmetic
            pass

    def _panel_specs(self) -> list:
        """Rects + fills of the rounded glass panels, measured from the real layout.

        Two panels only: the player card, and ONE merged shell behind the log
        and the command box. The shell's fill is flat log colour, fades across
        the gap between the log and the input row, then stays flat input colour
        - so that gap is a soft fade, not a divider line or a lighter band.
        """
        specs = []
        solid = str(self.theme.get("preset")) == "mono" or str(self.theme.get("bg_style")) == "mono"
        border = "#FFFFFF" if solid else blend(ACCENT, "#ffffff", 0.35)
        focus_alpha = 165 if STRONG_FOCUS else 70
        # Three panels: the player card, the toolbar bar under it (its own panel,
        # so the card can end at the progress bar and the two never touch) and
        # ONE merged shell behind the log and the command box.
        for name in ("card", "tools"):
            box = getattr(self, name, None)
            if box is None or not box.winfo_exists():
                continue
            w, h = box.winfo_width(), box.winfo_height()
            if w >= 4 and h >= 4:
                specs.append({"rect": (box.winfo_x() - 8, box.winfo_y() - 8,
                                        w + 16, h + 16), "radius": 16,
                              "fill": PANEL, "border": border, "border_alpha": 64})
        log_wrap = getattr(self, "log_wrap", None)
        entry_row = getattr(self, "entry_row", None)
        parts = []
        for widget, margin in ((log_wrap, 8), (entry_row, 6)):
            if widget is None or not widget.winfo_exists():
                continue
            w, h = widget.winfo_width(), widget.winfo_height()
            if w < 4 or h < 4:
                continue
            x, y = widget.winfo_x() - margin, widget.winfo_y() - margin
            parts.append((x, y, x + w + 2 * margin, y + h + 2 * margin))
        if parts:
            x0 = min(p[0] for p in parts)
            y0 = min(p[1] for p in parts)
            x1 = max(p[2] for p in parts)
            y1 = max(p[3] for p in parts)
            shell = {"rect": (x0, y0, x1 - x0, y1 - y0), "radius": 14,
                     "fill": (LOG_BG, ENTRY_BG), "border": border,
                     "border_alpha": focus_alpha}
            # The seam between the log box and the input box is the gap where the
            # backdrop showed through (sheen + gradient) as a flat, lighter band
            # that read as a solid line. Handing the gap to the shell as a fade
            # range makes the fill blend from the log colour to the input colour
            # right across it, with no band of its own.
            if (log_wrap is not None and entry_row is not None
                    and log_wrap.winfo_exists() and entry_row.winfo_exists()):
                seam_top = log_wrap.winfo_y() + log_wrap.winfo_height()
                seam_bottom = entry_row.winfo_y()
                if seam_bottom > seam_top:
                    shell["fade"] = (float(seam_top), float(seam_bottom))
            specs.append(shell)
        return specs

    _STAGE_KEYS = ("preset", "bg_style", "bg", "accent", "accent2", "palette_source",
                   "custom_hue", "backdrop_accents", "glass_opacity", "backdrop_dim",
                   "backdrop_blur", "grain", "brightness", "saturation", "contrast",
                   "vignette", "pattern_size", "pattern_direction", "particles", "motion",
                   "custom_bg")

    def _stage_key(self, w: int, h: int, specs: list):
        palette = tuple(self._art_colors) if str(self.theme.get("palette_source")) == "album" else ()
        parts = [w, h, palette]
        for key in self._STAGE_KEYS:
            value = self.theme.get(key)
            parts.append(tuple(value) if isinstance(value, list) else value)
        for spec in specs:
            parts.append((tuple(spec["rect"]), spec["fill"], spec["border"],
                          spec.get("border_alpha"), spec.get("radius"),
                          spec.get("fade")))
        return tuple(parts)

    def _refresh_stage(self) -> None:
        """Render the backdrop + rounded panels for the window's current size."""
        self._stage_after = None
        canvas = getattr(self, "bg_canvas", None)
        if self.headless or canvas is None or not canvas.winfo_exists():
            return
        try:
            from PIL import ImageTk
            self.root.update_idletasks()
            w, h = self.root.winfo_width(), self.root.winfo_height()
            if w < 8 or h < 8:
                return
            specs = self._panel_specs()
            key = self._stage_key(w, h, specs)
            img = self._stage_cache.get(key)
            if img is None:
                colors = self._art_colors if str(self.theme.get("palette_source")) == "album" else None
                img = paint_backdrop(self.theme, (w, h), colors, phase=0.0)
                img = draw_stage_panels(img, specs, self.theme)
                self._stage_cache[key] = img
                while len(self._stage_cache) > 8:
                    self._stage_cache.pop(next(iter(self._stage_cache)))
            self._bg_photo = ImageTk.PhotoImage(img, master=self.root)
            if self._bg_item is None or not canvas.find_withtag("bg"):
                canvas.delete("all")
                self._bg_item = canvas.create_image(0, 0, anchor="nw",
                                                    image=self._bg_photo, tags=("bg",))
            else:
                canvas.itemconfigure(self._bg_item, image=self._bg_photo)
            self._stage_size = (w, h)
            self._stage_key_now = key
            try:
                fps = int(self.theme.get("motion_fps") or 15)
            except (TypeError, ValueError):
                fps = 15
            self._motion_fps = max(5, min(30, fps))
            if key != self._motion_key:
                self._motion_photos = []
                self._motion_key = None
                self._motion_pending_key = None
                self._stop_motion()
            self._sync_motion()
        except Exception as exc:  # noqa: BLE001 - the backdrop is cosmetic
            self.debug(f"stage render failed: {type(exc).__name__}: {exc}")

    def _schedule_stage(self, immediate: bool = False) -> None:
        if self.headless or getattr(self, "bg_canvas", None) is None:
            return
        if immediate:
            self._refresh_stage()
            return
        if self._stage_after:
            try:
                self.root.after_cancel(self._stage_after)
            except Exception:  # noqa: BLE001
                pass
        self._stage_after = self.root.after(40, self._refresh_stage)

    def _on_root_configure(self, event=None) -> None:
        """Repaint the backdrop + panels whenever the window is resized."""
        if event is not None and event.widget is not self.root:
            return
        if self.headless:
            return
        try:
            size = (self.root.winfo_width(), self.root.winfo_height())
        except Exception:  # noqa: BLE001
            return
        if size != self._stage_size and size[0] >= 8 and size[1] >= 8:
            self._schedule_stage()
            self._fit_soon()            # keep both titles fitted to the new width

    def _motion_on(self) -> bool:
        """Drift runs only while playing, focused, motion is on and not reduced."""
        if self.headless or not self._playing or self.theme.get("reduced_motion"):
            return False
        if str(self.theme.get("motion") or "off") == "off":
            return False
        if str(self.theme.get("preset")) == "mono":
            return False
        try:
            return bool(self.root.winfo_exists() and self.root.winfo_viewable()
                        and foreground_is(self.root))
        except Exception:  # noqa: BLE001
            return False

    def _sync_motion(self) -> None:
        if not self._motion_on():
            self._stop_motion()
            if self._motion_photos and self._bg_item is not None and self._bg_photo is not None:
                try:
                    self.bg_canvas.itemconfigure(self._bg_item, image=self._bg_photo)
                except Exception:  # noqa: BLE001
                    pass
            return
        if not self._motion_photos:
            key = getattr(self, "_stage_key_now", None)
            if key is None or self._motion_pending_key == key:
                return
            self._motion_pending_key = key
            w, h = self._stage_size
            specs = self._panel_specs()
            theme = dict(self.theme)
            colors = list(self._art_colors) if str(theme.get("palette_source")) == "album" else None
            threading.Thread(target=self._build_motion_frames,
                             args=(key, w, h, specs, theme, colors, 5), daemon=True).start()
            return
        self._start_motion()

    def _set_palette(self, colors) -> None:
        """Album-art glow colours arrived from load_art (worker thread -> pump)."""
        picked = [str(c).lower() for c in (colors or [])
                  if isinstance(c, str) and len(c) == 7 and c.startswith("#")][:3]
        if picked == self._art_colors:
            return
        self._art_colors = picked
        if (picked and str(self.theme.get("palette_source") or "album") == "album"
                and str(self.theme.get("bg_style")) != "mono"):
            self._schedule_stage()

    def _handle_motion_frames(self, payload) -> None:
        """Pre-rendered drift frames arrived: keep them only if the stage matches."""
        try:
            key, frames = payload
            if key != getattr(self, "_stage_key_now", None) or self._bg_photo is None:
                return
            if self._motion_key == key:
                return
            from PIL import ImageTk
            extras = [ImageTk.PhotoImage(img, master=self.root) for img in frames]
        except Exception as exc:  # noqa: BLE001 - motion is cosmetic
            self._motion_pending_key = None
            self.debug(f"motion frames apply failed: {type(exc).__name__}: {exc}")
            return
        self._motion_photos = [self._bg_photo] + extras
        self._motion_key = key
        self._motion_pending_key = None
        self._motion_index = 0
        self._sync_motion()

    def _build_motion_frames(self, key, w, h, specs, theme, colors, frames) -> None:
        """Worker thread: pre-render a few phase-shifted frames (no Tk touched)."""
        try:
            out = []
            for i in range(1, frames + 1):
                img = paint_backdrop(theme, (w, h), colors, phase=i / (frames + 1))
                out.append(draw_stage_panels(img, specs, theme))
            self.events.put(("motion_frames", (key, out)))
        except Exception as exc:  # noqa: BLE001
            self.debug(f"motion frames failed: {type(exc).__name__}: {exc}")

    def _start_motion(self) -> None:
        if self._motion_after is None and self._motion_on() and self._motion_photos:
            delay = int(1000 / max(5, self._motion_fps))
            self._motion_after = self.root.after(delay, self._tick_motion)

    def _stop_motion(self) -> None:
        if getattr(self, "_motion_after", None):
            try:
                self.root.after_cancel(self._motion_after)
            except Exception:  # noqa: BLE001
                pass
        self._motion_after = None
        self._motion_index = 0

    def _tick_motion(self) -> None:
        self._motion_after = None
        if not self._motion_on() or not self._motion_photos:
            self._sync_motion()
            return
        self._motion_index = (self._motion_index + 1) % len(self._motion_photos)
        try:
            self.bg_canvas.itemconfigure(self._bg_item, image=self._motion_photos[self._motion_index])
        except Exception:  # noqa: BLE001
            return
        delay = int(1000 / max(5, self._motion_fps))
        self._motion_after = self.root.after(delay, self._tick_motion)

    def _clock_fonts(self):
        size = str(getattr(self, "theme", {}).get("clock_size") or "small")
        big, small = {"small": (8, 7), "medium": (10, 8), "large": (13, 10)}.get(size, (8, 7))
        family = pick_family(CLOCK_FONT, "Segoe UI Semibold")
        return (family, max(7, int(round(big * TEXT_SCALE / 100.0)))), fs(small)

    def _update_clock(self, force: bool = False) -> None:
        """Show the local time (6:10 PM) and date (12/29/26) in the top-left callout."""
        if getattr(self, "clock_label", None) is None:
            return
        if force:
            tfont, dfont = self._clock_fonts()
            self.clock_label.configure(font=tfont)
            self.date_label.configure(font=dfont)
            self._clock_cache = None      # new labels (after a rebuild) start empty
        clock_text, date_text = format_clock()
        theme = getattr(self, "theme", {})
        cache = (clock_text if theme.get("show_clock", True) else "",
                 date_text if theme.get("show_date", True) else "")
        if cache == self._clock_cache:
            return
        self._clock_cache = cache
        self.clock_label.configure(text=cache[0])
        self.date_label.configure(text=cache[1])

    def _tick_clock(self) -> None:
        self._clock_after = None
        try:
            if not self.root.winfo_exists():
                return
            self._update_clock()
        except Exception:  # noqa: BLE001 - the clock must never break the app
            return
        self._clock_after = self.root.after(1000, self._tick_clock)

    def _start_clock(self) -> None:
        if self.headless:
            return
        if getattr(self, "_clock_after", None):
            try:
                self.root.after_cancel(self._clock_after)
            except Exception:  # noqa: BLE001
                pass
        self._clock_after = None
        self._update_clock(force=True)
        self._tick_clock()

    # ------------------------------------------------------------- drawing
    def _draw_progress(self) -> None:
        """White bar, slim black playhead, current time above it, total at the right.

        The tick is a 2 px needle pinned to the exact position, and the time sits
        above the track instead of inside a black box, so the needle never grows
        into a wide block. The track stops short of the total-length text.
        """
        bar = self.progress
        bar.delete("all")
        width, height = bar.winfo_width(), bar.winfo_height()
        if width <= 1 or height <= 1:
            return
        mid = height - 4                     # track sits low: the time lives above
        pad = 2                              # keeps the length clear of the canvas edge
        label = mmss(self._total_ms) if self._total_ms else ""
        gap = self._time_font.measure(label) + 7 if label else 0
        end = max(10, width - pad - gap)     # right end of the track itself
        bar.create_rectangle(0, mid - 2, end, mid + 2,
                             fill=blend(MUTED, PANEL, 0.25), outline="")
        done = min(int(round(end * self._progress_pct)), end)
        bar.create_rectangle(0, mid - 2, done, mid + 2, fill=WHITE, outline="")
        if not self._total_ms:
            return
        # South-east anchor: centred on the bar (the old anchor="e" at mid) the
        # 13 px text box ran to y=23 in a 20 px canvas and its right column sat
        # on the edge, so the digits were shaved at the bottom and right. Sitting
        # it on the bottom edge, 2 px in, keeps the whole label inside.
        bar.create_text(width - pad, height, text=label, anchor="se",
                        fill=WHITE, font=self._time_font)
        now = mmss(self._elapsed_ms())
        half = self._time_font.measure(now) / 2
        text_x = max(half + 1, min(done, width - half - 1))
        bar.create_line(done, 11, done, mid + 2, fill="#000000", width=2)
        bar.create_text(text_x, 0, text=now, anchor="n", fill=WHITE,
                        font=self._time_font)

    def _elapsed_ms(self) -> float:
        """Position in the track right now, extrapolated from the last poll."""
        if not self._playing:
            return self._progress_ms
        return self._progress_ms + (time.monotonic() - self._synced) * 1000

    def _draw_dot(self, level: int = 0) -> None:
        """Antialiased ring that fills clockwise with the mic level.

        A square-root curve over a decaying peak: quiet mics still produce a
        visible red arc instead of sitting at one notch, and a mute slash shows
        when nothing is being recorded.
        """
        pct = 0.0
        if self.listening:
            self._dot_peak = max(level, self._dot_peak * 0.985, 120)
            pct = min(1.0, (level / self._dot_peak) ** 0.5) if level else 0.0
        pct = round(pct * 25) / 25        # 25 steps: ~4x fewer ring renders, looks identical
        key = (pct, self.listening)
        if key == getattr(self, "_dot_key", None) and self.dot.find_all():
            return                            # nothing changed: skip the redraw
        self._dot_key = key
        try:
            track = blend(MUTED, BG, 0.55)     # visible, but quiet next to a red arc
            self._dot_img = ring_photo(RING, pct, DOT, track, self.listening,
                                       master=self.root)
        except Exception:  # noqa: BLE001 - no PIL: plain canvas fallback
            self.dot.delete("all")
            self.dot.create_oval(2, 2, RING - 2, RING - 2, width=2,
                                 outline=DOT if self.listening else MUTED)
            return
        self.dot.delete("all")
        self.dot.create_image(RING // 2, RING // 2, image=self._dot_img)

    def write(self, text: str, tag: str) -> None:
        """Append one feedback row to the merged list (sentence case).

        A ✓ result stays green ("ok"); a write Spotify's read-back did not
        confirm ends in ✗ and is shown amber ("warn") instead.
        """
        row = sentence_case(text)
        if tag == "ok" and row.rstrip().endswith(sc.UNCONFIRMED_MARK):
            tag = "warn"
        self._feed_add(f"  {row}", tag)

    def _feed_add(self, text: str, tag: str) -> None:
        """Add a row; the whole session stays scrollable, newest at the bottom.

        Identical rows arriving back to back are dropped: a retry loop used to fill
        the whole box with the same line.
        """
        now = time.monotonic()
        if self.feed and self.feed[-1][0] == text and now - self._feed_last < 3.0:
            return
        self._feed_last = now
        self.debug(f"feed [{tag}] {text.strip()}")
        self.feed.append((text, tag))
        del self.feed[:-FEED_HISTORY]
        self._render_feed()

    def _render_feed(self) -> None:
        """Redraw the merged box without moving a view the user scrolled back.

        Collapsed it holds the whole session (FEED_HISTORY rows) for scrolling;
        expanded it holds only the newest FEED_EXPANDED (99) rows.
        """
        # follow the newest row only when the view already sits at the bottom:
        # reading older results must not be yanked forward by new feedback
        follow = self.log.yview()[1] >= 0.999
        top = self.log.yview()[0]
        rows = self.feed[-FEED_EXPANDED:] if self._log_expanded else self.feed
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        if not rows:
            self.log.insert("end", "No commands yet \u2014 say or type one", "muted")
        else:
            for index, (text, tag) in enumerate(rows):
                # no trailing newline: it made a 1-row box show a blank line
                self.log.insert("end", ("\n" if index else "") + text, tag)
        if follow:
            self.log.see("end")
        else:
            self.log.yview_moveto(top)     # stay where the user was reading
        self.log.configure(state="disabled")
        self._schedule_log_fade()          # after Tk has laid the new rows out

    # ------------------------------------------------------- log bottom fade
    FADE_STEPS = 6      # shades between the full text colour and the fade limit
    FADE_MAX = 0.5      # blend at most half-way to the log colour - never hidden

    def _feed_colours(self) -> dict:
        """Text colour of each feedback tag (for blending the fade shades)."""
        return {"heard": MUTED, "cmd": ACCENT, "muted": MUTED, "ok": OK,
                "err": ERR, "info": ACCENT, "warn": WARN}

    def _build_fade_tags(self) -> None:
        """(Re)create the per-colour fade tags for the current theme."""
        names = []
        for base_name, colour in self._feed_colours().items():
            for step in range(1, self.FADE_STEPS + 1):
                tag = f"fade_{base_name}_{step}"
                factor = self.FADE_MAX * step / self.FADE_STEPS
                # blend(fg, bg, t): t=0 gives bg - so t=0 here is the full text colour
                self.log.tag_configure(tag, foreground=blend(LOG_BG, colour, factor))
                names.append(tag)
        self._fade_tag_names = names

    def _schedule_log_fade(self) -> None:
        """Apply the fade once Tk has finished laying the log out (coalesced)."""
        if getattr(self, "_fade_pending", False):
            return
        self._fade_pending = True
        try:
            self.root.after_idle(self._apply_log_fade)
        except tk.TclError:
            self._fade_pending = False

    def _apply_log_fade(self) -> None:
        """Gently fade the lowest visible log rows as they reach the command box.

        Spatial, not logical: it looks at each row's on-screen position
        (dlineinfo), so it follows the mouse wheel, the arrow keys and a resize.
        Rows in the bottom ~2.5 lines blend toward the log colour by at most
        FADE_MAX (50%): a soft fade, never a hidden row.
        """
        self._fade_pending = False
        log = getattr(self, "log", None)
        tag_names = getattr(self, "_fade_tag_names", None)
        if log is None or not tag_names or not log.winfo_exists():
            return
        try:
            height = log.winfo_height()
            if height <= 1:
                return
            for name in tag_names:
                log.tag_remove(name, "1.0", "end")
            line_h = max(1, self._log_font.metrics("linespace"))
            zone = max(20.0, line_h * 2.5)        # the bottom ~2.5 rows fade
            base_names = set(self._feed_colours())
            top = log.index("@0,0")
            line = int(str(top).split(".")[0])
            while True:
                info = log.dlineinfo(f"{line}.0")
                if info is None:
                    break
                y, lh = info[1], info[3]
                depth = (y + lh) - (height - zone)
                if depth > 0:
                    step = int(round(depth / zone * self.FADE_STEPS))
                    step = max(1, min(self.FADE_STEPS, step))
                    tags = [t for t in log.tag_names(f"{line}.0") if t in base_names]
                    if tags:
                        tag = f"fade_{tags[0]}_{step}"
                        log.tag_add(tag, f"{line}.0", f"{line}.end")
                        log.tag_raise(tag)
                if y >= height:
                    break
                line += 1
        except tk.TclError:
            pass

    # ---------------------------------------------------------- log expand
    def toggle_log(self) -> None:
        """The Log button: show up to 99 entries, or fold back to 5 rows."""
        if self._log_expanded:
            self._collapse_log()
        else:
            self._expand_log()

    def _sync_log_btn(self) -> None:
        """Lit while the log is expanded, quiet when it is back to 5 rows."""
        if getattr(self, "log_btn", None) is None:
            return
        resting = blend(ACCENT2, PANEL2, 0.25) if self._log_expanded else button_face()
        self.log_btn._resting_bg = resting           # noqa: SLF001 - see pressable()
        self.log_btn.configure(bg=resting, fg=ACCENT2,
                               activebackground=pressed_shade(resting))

    def _expand_log(self) -> None:
        """Grow the window by the rows the log gains; remembers the compact rect."""
        self._collapsed_rect = window_rect(self.root)
        self._log_expanded = True
        self._sync_log_btn()
        self._render_feed()
        self._grow_log()

    def _log_extra(self, rows: int) -> int:
        """Pixels the window needs for `rows` log rows beyond the 5-row baseline."""
        font = getattr(self, "_log_font", None)
        if font is None:
            return 0
        try:
            return max(0, int(rows) - FEED_LINES) * font.metrics("linespace")
        except tk.TclError:
            return 0

    def _apply_log_rows(self) -> None:
        """Grow the compact window when the Log rows setting asks for more rows.

        place() resets the window to the theme's WINDOW size, so this runs right
        after it (in _build and _go_borderless). With the default 5 rows it does
        nothing at all.
        """
        if self.headless:
            return
        extra = self._log_extra(LOG_ROWS)
        if extra <= 0:
            return
        try:
            x, y, width, height = window_rect(self.root)
            set_window_rect(self.root, x, y, width, height + extra)
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    def _grow_log(self) -> None:
        """Resize the window to show the expanded log, clamped to the monitor.

        Reads the *current* rectangle as the base, so it also works right after
        a theme rebuild and from _go_borderless(), whose place() resets the
        window to the compact size.
        """
        if not self._log_expanded or getattr(self, "log", None) is None:
            return
        x, y, width, height = window_rect(self.root)
        self._collapsed_rect = (x, y, width, height)   # the compact size to fold back to
        left, top, right, bottom = work_area(self.root)
        extra = self._log_extra(FEED_EXPANDED)
        target = min(height + extra, max(height, bottom - top - 16))
        # grow downwards from the header; slide up only when the bottom would
        # pass the work area, so the input box never hides behind the taskbar
        x = max(left + 8, min(x, right - 8 - width))
        y = max(top + 8, min(y, bottom - 8 - target))
        set_window_rect(self.root, x, y, width, target)
        self._log_to_end()               # always land on the newest row

    def _collapse_log(self) -> None:
        """Back to the compact 5-row log, in the spot the window grew from."""
        self._log_expanded = False
        self._sync_log_btn()
        self._render_feed()
        base = self._collapsed_rect
        self._collapsed_rect = None
        if base:
            x, y, base_w, base_h = base
        else:
            x, y, _w, _h = window_rect(self.root)
            try:
                base_w, base_h = (int(part) for part in WINDOW.lower().split("x", 1))
                base_h += self._log_extra(LOG_ROWS)
            except ValueError:
                base_w, base_h = self.root.winfo_width(), self.root.winfo_height()
        base_w, base_h = max(base_w, MIN_W), max(base_h, MIN_H)
        # the saved spot is normally where it came from; keep it on the monitor
        left, top, right, bottom = work_area(self.root)
        x = max(left + 8, min(x, right - 8 - base_w))
        y = max(top + 8, min(y, bottom - 8 - base_h))
        set_window_rect(self.root, x, y, base_w, base_h)
        self._log_to_end()               # the newest row is the one to land on

    def _log_to_end(self) -> None:
        """Pin the log to the newest row once Tk has applied the new height.

        Tk reshapes the Text widget a moment after the window resize, and that
        reshape keeps the old top fraction - so scrolling before it would leave
        the collapsed log showing the middle of the session instead of the end.
        """
        def pin() -> None:
            if getattr(self, "log", None) is not None and self.log.winfo_exists():
                self.log.yview_moveto(1.0)
                self._apply_log_fade()
        self.root.after(30, pin)

    def _log_scroll(self, lines: int) -> None:
        """Scroll the activity log by `lines` (negative = older)."""
        self.log.yview_scroll(int(lines), "units")
        self._apply_log_fade()             # the fade follows whatever reached the bottom

    def _log_wheel(self, event) -> str:
        """Mouse wheel over the log scrolls the log, not the window."""
        steps = max(1, abs(int(getattr(event, "delta", 0))) // 120)
        self._log_scroll(-2 * steps if event.delta > 0 else 2 * steps)
        return "break"

    # ---------------------------------------------------------- debug log
    def debug(self, message: str) -> None:
        """Record one line of what Curator is actively doing while the debug log is on.

        Safe from any thread (poller, listener reader, command worker): the line is
        timestamped, kept in the tail for redraws, queued for the Debug window and
        appended to snapshots/debug.log. Does nothing while the debug log is off.
        """
        if not self._debug_on:
            return
        now = time.time()
        line = (f"{time.strftime('%H:%M:%S', time.localtime(now))}."
                f"{int((now % 1) * 1000):03d}  {message}")
        with self._debug_lock:
            self._debug_tail.append(line)
            self._debug_pending.append(line)
            try:
                DEBUG_LOG.parent.mkdir(parents=True, exist_ok=True)
                with DEBUG_LOG.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                pass

    def toggle_debug(self) -> None:
        """The Debug button: start the live debug log (and its window), or stop both."""
        if self._debug_on:
            self.stop_debug()
        else:
            self.start_debug()

    def start_debug(self) -> None:
        """Turn the live debug log on: clean file, empty tail, Debug window open."""
        if self._debug_on:
            self._open_debug_window()          # already on: just bring the window back
            return
        self._debug_on = True
        with self._debug_lock:
            self._debug_tail.clear()
            self._debug_pending.clear()
        try:
            DEBUG_LOG.parent.mkdir(parents=True, exist_ok=True)
            DEBUG_LOG.write_text("", encoding="utf-8")   # every run starts clean
        except OSError:
            pass
        self._debug_beat = time.monotonic()
        self._sync_debug_btn()
        self.debug(f"--- debug log on -> {DEBUG_LOG} ---")
        self.debug(f"state: playing={self._playing} voice_on={self._voice_on} "
                   f"mic_ready={self._mic_ready} hands_free={self._wake} "
                   f"polls {POLL_PLAYING}s/{POLL_PAUSED}s playing/paused for "
                   f"{POLL_FAST_WINDOW:.0f}s after a command or track change, else "
                   f"{POLL_SLOW}s playing / {POLL_IDLE}s idle; hidden "
                   f"{POLL_HIDDEN_PLAYING}s/{POLL_HIDDEN_PAUSED}s; "
                   f"{POLL_BACKOFF}s after an error; "
                   f"hands-free window {LISTEN_SECONDS:.0f} s")
        self._open_debug_window()

    def stop_debug(self) -> None:
        """Turn the live debug log off and close its window; debug.log keeps the record."""
        if not self._debug_on:
            return
        self.debug("--- debug log off ---")
        self._debug_on = False
        with self._debug_lock:
            self._debug_pending.clear()
        self._sync_debug_btn()
        win, self._debug_win = self._debug_win, None
        self._debug_text = None
        if win is not None and win.winfo_exists():
            win.destroy()

    def _debug_on_startup(self) -> None:
        """Launch hook for Settings > Debug on Startup."""
        if self.session.config.get("debug_on_startup"):
            self.start_debug()

    def _auto_update(self) -> None:
        """Settings > Auto-update: install a newer build in the background at launch.

        Worker thread. Only code/docs from the GitHub archive are written (see
        sc.update_allows): config, login token, theme, snapshots, backups and
        personal edit recipes are never touched, and nothing is deleted. The
        running window keeps using what it loaded; the new code runs next launch.
        """
        token = str(self.session.config.get("github_token") or "")
        try:
            newer = sc.check_for_update(token=token)
            if not newer:
                self.debug("auto-update: already on the newest version")
                return
            self.debug(f"auto-update: version {newer} available - installing")
            changed = sc.apply_update(token=token)
            self.events.put(("info", f"updated to {newer} - restart Curator to use it "
                                     f"({len(changed)} files)"))
        except (OSError, sc.PlanError) as exc:
            # No connection (URLError and TimeoutError are OSErrors), GitHub
            # unreachable or no curl: skip quietly and carry on - the app starts
            # and works offline exactly as before.
            self.debug(f"auto-update: skipped - offline or GitHub unreachable ({exc})")
        except Exception as exc:  # noqa: BLE001 - an update must never break launch
            self.debug(f"auto-update failed: {type(exc).__name__}: {exc}")

    def _sync_debug_btn(self) -> None:
        """Lit while the debug log is on, quiet when it is off."""
        if getattr(self, "debug_btn", None) is None:
            return
        resting = blend(ACCENT2, PANEL2, 0.25) if self._debug_on else button_face()
        self.debug_btn._resting_bg = resting           # noqa: SLF001 - see pressable()
        self.debug_btn.configure(bg=resting, fg=ACCENT2,
                                 activebackground=pressed_shade(resting))

    def _open_debug_window(self) -> None:
        """The live Debug panel: tails the debug lines as they are written."""
        if self.headless:
            return                        # headless: debug.log only, never a window
        if self._debug_win is not None and self._debug_win.winfo_exists():
            self._debug_win.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Debug")
        win.configure(bg=BG)
        self._debug_win = win
        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=8, pady=(7, 3))
        caption = tk.Label(head, text="Debug", bg=BG, fg=FG, font=("Segoe UI", 11, "bold"))
        caption.pack(side="left")
        chip_button(head, "\u2715", fg=ERR, hot_fg="#ff9fb0", command=self.stop_debug)
        attach_drag(win, head, caption)
        tk.Label(win, text="Live \u00b7 what Curator is doing right now "
                           "\u00b7 also saved to snapshots/debug.log",
                 bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", padx=11, pady=(0, 4))
        body = tk.Frame(win, bg=PANEL2)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        scroll = tk.Scrollbar(body, width=10, bg=PANEL2, troughcolor=PANEL2, bd=0,
                              highlightthickness=0, activebackground=ACCENT)
        text = tk.Text(body, width=76, height=18, bg=PANEL2, fg=FG, relief="flat", bd=0,
                       font=("Consolas", 8), wrap="word", padx=6, pady=5,
                       selectbackground=PANEL, selectforeground=FG, takefocus=0,
                       yscrollcommand=scroll.set, state="disabled")
        scroll.configure(command=text.yview)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.bind("<MouseWheel>", lambda event: self._debug_wheel(event, text))
        self._debug_text = text
        win.protocol("WM_DELETE_WINDOW", self.stop_debug)
        win.bind("<Escape>", lambda _e: self.stop_debug())
        win.update_idletasks()
        self._draw_debug_tail()
        # sits beside the curator: left like Commands, or right while Commands is open
        side = "left"
        if (self.commands_win is not None and self.commands_win.winfo_exists()
                and self.commands_win.winfo_viewable()):
            side = "right"
        panel_place(win, DEBUG_SIZE[0], DEBUG_SIZE[1], side, anchor=self.root)
        win.lift()

    def _debug_wheel(self, event, text) -> str:
        """Mouse wheel over the Debug window scrolls its lines, not the window."""
        steps = max(1, abs(int(getattr(event, "delta", 0))) // 120)
        text.yview_scroll(-3 * steps if event.delta > 0 else 3 * steps, "units")
        return "break"

    def _draw_debug_tail(self) -> None:
        """Fill a fresh Debug window with the lines this run already recorded."""
        text = self._debug_text
        if text is None or not text.winfo_exists():
            return
        with self._debug_lock:
            lines = list(self._debug_tail)
            self._debug_pending.clear()      # everything up to now is drawn right here
        text.configure(state="normal")
        text.delete("1.0", "end")
        if lines:
            text.insert("end", "\n".join(lines))
        text.configure(state="disabled")
        text.see("end")

    def _debug_drain(self) -> None:
        """Draw the lines recorded since the last pump (called on the Tk thread)."""
        with self._debug_lock:
            if not self._debug_pending:
                return
            lines = self._debug_pending[:]
            self._debug_pending.clear()
        text = self._debug_text
        if text is None or not text.winfo_exists():
            return
        follow = text.yview()[1] >= 0.999
        text.configure(state="normal")
        for line in lines:
            text.insert("end", ("\n" if text.index("end-1c") != "1.0" else "") + line)
        rows = int(text.index("end-1c").split(".")[0])
        if rows > DEBUG_HISTORY:
            text.delete("1.0", f"{rows - DEBUG_HISTORY + 1}.0")
        text.configure(state="disabled")
        if follow:
            text.see("end")

    def _debug_tick(self) -> None:
        """Countdown while the hands-free window is open, else a slow heartbeat."""
        now = time.monotonic()
        if self._wake and not self._holding:
            if now - self._debug_beat >= 1.0:
                self._debug_beat = now
                self.debug(f"hands-free window: {max(0.0, self._listen_until - now):.1f} s left")
        elif now - self._debug_beat >= 5.0:
            self._debug_beat = now
            self.debug(f"heartbeat: playing={self._playing} mic_ready={self._mic_ready} "
                       f"voice_on={self._voice_on} listening={self.listening} "
                       f"commands_waiting={self._cmd_queue.qsize()}")

    def open_settings(self) -> None:
        """Input device, hold key and recognition settings, without editing JSON."""
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Settings")
        win.configure(bg=BG)
        self.settings_win = win
        config = dict(sc.load_config())

        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=8, pady=(7, 3))
        caption = tk.Label(head, text="Settings", bg=BG, fg=FG, font=("Segoe UI", 11, "bold"))
        caption.pack(side="left")
        chip_button(head, "\u2715", fg=ERR, hot_fg="#ff9fb0", command=win.destroy)
        attach_drag(win, head, caption)

        body = tk.Frame(win, bg=BG)
        body.pack(padx=10, pady=(2, 4))

        def row(label: str, tip: str = "") -> "tuple[tk.Frame, tk.Label]":
            """One setting line. With `tip`, hovering the setting NAME explains it."""
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", pady=2)
            name = tk.Label(line, text=label, bg=BG, fg=MUTED, width=16, anchor="w",
                            font=("Segoe UI", 8))
            name.pack(side="left")
            if tip:
                Tooltip(name, tip)
            return line, name

        def pick(line: tk.Frame, values: list, current: str):
            """Dropdown plus its widget (the tooltip needs the widget)."""
            var = tk.StringVar(value=current)
            menu = tk.OptionMenu(line, var, *values)
            menu.configure(bg=PANEL2, fg=FG, activebackground=PANEL2, activeforeground=FG,
                           highlightthickness=0, bd=0, width=24, anchor="w",
                           font=("Segoe UI", 8))
            menu["menu"].configure(bg=PANEL2, fg=FG, activebackground=ACCENT,
                                   activeforeground=BG, font=("Segoe UI", 8))
            menu.pack(side="left")
            return var, menu

        def field(line: tk.Frame, value):
            var = tk.StringVar(value=str(value))
            entry = tk.Entry(line, textvariable=var, width=8, bg=PANEL2, fg=FG, bd=0,
                             insertbackground=FG, font=("Segoe UI", 8))
            entry.pack(side="left")
            return var, entry

        devices = sc.list_input_devices()
        labels = [f"{index} \u00b7 {name[:21]}" for index, name in devices] \
            or ["0 \u00b7 default device"]
        current_device = config.get("mic_device", 0)
        line, _name = row(
            "Input Device",
            "The microphone Curator records your voice commands from.\n"
            "It changes the capture device for the voice listener only - Windows' "
            "own default microphone is left alone. If it points at the wrong "
            "device, voice commands hear nothing. Apply restarts the listener so "
            "the new device is used straight away.")
        device_var, device_widget = pick(
            line, labels,
            next((lab for lab in labels if lab.split(" ")[0] == str(current_device)), labels[0]))
        Tooltip(device_widget,
                "Which microphone records your commands.\n"
                "Pick your headset or SteelSeries Sonar here; Apply restarts the listener.")

        by_label = {spec[2]: name for name, spec in sc.HOLD_KEYS.items()}
        chosen_key = config.get("hold_key", "numpad_enter")
        line, _name = row(
            "Hold Key",
            "The push-to-talk key: hold it down, speak, release to send.\n"
            "Curator watches this key with a Windows keyboard hook and swallows it "
            "while its own window is focused, so the key does not also act in the "
            "text box; in other apps it keeps its normal job. Enter on the main "
            "keyboard is never taken, so typing still submits with Enter.")
        key_var, key_widget = pick(
            line, list(by_label),
            sc.HOLD_KEYS.get(chosen_key, sc.HOLD_KEYS["numpad_enter"])[2])
        Tooltip(key_widget,
                "Push-to-talk key: hold it, speak, release.\n"
                "Numpad Enter keeps the regular Enter free for typing. "
                "Numpad Enter needs the extended key flag, which is why the plain "
                "Enter still submits the text box.")

        global_var = tk.BooleanVar(value=bool(config.get("hold_key_global")))
        line, _name = row(
            "Works From",
            "Where the hold key is allowed to start a recording.\n"
            "Off: only while the Curator window is focused - the key behaves "
            "normally everywhere else. On: from any app; the key is not swallowed "
            "there, so the app in front still receives it too.")
        global_widget = tk.Checkbutton(
            line, text="Any app (key keeps working there)",
            variable=global_var, bg=BG, fg=FG, selectcolor=PANEL2,
            activebackground=BG, activeforeground=FG, highlightthickness=0,
            bd=0, font=("Segoe UI", 8))
        global_widget.pack(side="left")
        Tooltip(global_widget,
                "Off: a hold only records while the Curator window is focused.\n"
                "On: it records from any app. The key is not swallowed there, so the "
                "other app still receives it.")

        model_names = [m["name"] for m in sc.SPEECH_MODELS]
        model_sizes = ", ".join(f"{m['name']} ~{m['size_mb']} MB" for m in sc.SPEECH_MODELS)
        line, _name = row(
            "Whisper Model",
            "The speech-recognition model that turns a recorded clip into text - "
            "it runs on this PC, no account and no cloud.\n"
            f"Download sizes (once, on first use): {model_sizes}.\n"
            f"{sc.RECOMMENDED_MODEL} is recommended: fastest and the best fit for "
            "short commands. Changing the model downloads it once, and Apply "
            "restarts the listener with it.")
        model_var, model_widget = pick(
            line, model_names,
            str((config.get("local_stt") or {}).get("model") or sc.RECOMMENDED_MODEL))
        Tooltip(model_widget,
                "\n".join(
                    f"{m['name']}{' (recommended)' if m['recommended'] else ''} - "
                    f"~{m['size_mb']} MB, {m['speed']}, {m['notes']}."
                    for m in sc.SPEECH_MODELS)
                + "\nSwitching downloads the model once (no account needed); the "
                  "installer is the same size for every model.")
        tk.Label(body, bg=BG, fg=blend(MUTED, BG, 0.75), justify="left", wraplength=300,
                 font=("Segoe UI", 7),
                 text=f"{sc.RECOMMENDED_MODEL} recommended (fastest, ~"
                      f"{sc.speech_model(sc.RECOMMENDED_MODEL)['size_mb']} MB)  \u00b7  "
                      + "  \u00b7  ".join(f"{m['name']} ~{m['size_mb']} MB"
                                           for m in sc.SPEECH_MODELS
                                           if not m["recommended"])).pack(anchor="w")

        line, _name = row(
            "Wake Level",
            "How loud the microphone must be for the listening mic to count sound as "
            "speech (peak level; 900 is the default).\n"
            "At or above it starts a phrase, below it is ignored. Raise it in a "
            "noisy room so background sound does not trigger; lower it for a quiet "
            "mic that never triggers. Holding the push-to-talk key ignores this.")
        threshold_var, threshold_widget = field(line,
                                                config.get("voice_threshold", 900))
        Tooltip(threshold_widget,
                "How loud the microphone must be for the listening mic to count sound "
                "as speech (peak level). 900 is the default; raise it in a noisy room, "
                "lower it for a quiet mic.")

        line, _name = row(
            "Pause (ms)",
            "How long you must stop talking before the listening mic sends the clip "
            "(450 ms = 0.45 s is the default).\n"
            "After speech, the listener waits for this much silence and then sends "
            "what it heard. Lower = snappier but can cut you off mid-sentence; "
            "higher = waits longer. Push-to-talk sends on release instead.")
        silence_var, silence_widget = field(line,
                                            config.get("voice_silence_ms", 450))
        Tooltip(silence_widget,
                "How long you have to stop talking before the listening mic sends the "
                "clip. 450 ms is the default; lower is snappier but can cut you off mid-sentence.")

        debug_var = tk.BooleanVar(value=bool(config.get("debug_on_startup")))
        line, _name = row(
            "Debug on Startup",
            "Run the live debug log automatically every time Curator starts.\n"
            "While the debug log is on, Curator records what it is actively doing - "
            "listener start-up and mic control, each clip and how long speech "
            "recognition took, every spoken or typed command and what it matched, "
            "the hands-free listening window countdown, every Spotify poll and its "
            "result - into snapshots/debug.log and shows it live in the Debug window. "
            "The Debug button turns the same log on or off at any time. Leave this "
            "off for everyday use: it writes a line every second or so. Apply saves "
            "the choice; it takes effect the next time Curator starts.")
        debug_widget = tk.Checkbutton(
            line, text="Open the Debug log at every launch",
            variable=debug_var, bg=BG, fg=FG, selectcolor=PANEL2,
            activebackground=BG, activeforeground=FG, highlightthickness=0,
            bd=0, font=("Segoe UI", 8))
        debug_widget.pack(side="left")
        Tooltip(debug_widget,
                "On: Curator launches with the live debug log already capturing and "
                "its window open.\nOff: nothing is recorded until you click Debug. "
                "Apply saves it; used from the next launch.")

        auto_var = tk.BooleanVar(value=bool(config.get("auto_update")))
        line, _name = row(
            "Auto-Update",
            "Install newer versions of Curator automatically when one is released.\n"
            "At every launch, in the background, Curator asks GitHub for the newest "
            "version. If it is newer, the code is downloaded and installed ready for "
            "the next launch. Your config.json (settings, Client ID, mic, hold key), "
            "login token, theme (appearance.json), snapshots, backups and personal "
            "edit recipes are never overwritten or deleted.")
        auto_widget = tk.Checkbutton(
            line, text="Install new versions on launch",
            variable=auto_var, bg=BG, fg=FG, selectcolor=PANEL2,
            activebackground=BG, activeforeground=FG, highlightthickness=0,
            bd=0, font=("Segoe UI", 8))
        auto_widget.pack(side="left")
        Tooltip(auto_widget,
                "On: checks GitHub for a newer version at launch and installs it in "
                "the background (the new version runs next launch).\nOff: never "
                "checks. Settings, theme and your data are never touched. Apply "
                "saves it; used from the next launch.")

        headless_var = tk.BooleanVar(value=bool(config.get("headless")))
        line, _name = row(
            "Headless",
            "Run Curator without a window: voice commands only, with a tray icon.\n"
            "On: every launch starts tray-only. The Curator window never appears - "
            "just its icon in the system tray (same logo). Voice still works "
            f"hands-free ({wake_say()}), the hold key works from "
            "any app, and "
            "right-click the tray icon -> Exit closes it. Off: launches with the "
            "normal window. Apply saves it; used from the next launch.")
        headless_widget = tk.Checkbutton(
            line, text="Tray only - no window (voice commands)",
            variable=headless_var, bg=BG, fg=FG, selectcolor=PANEL2,
            activebackground=BG, activeforeground=FG, highlightthickness=0,
            bd=0, font=("Segoe UI", 8))
        headless_widget.pack(side="left")
        Tooltip(headless_widget,
                "On: launch with just the tray icon (same logo) and voice commands - "
                "no window. Right-click the tray icon -> Exit to close it.\nOff: the "
                "normal window. Apply saves it; used from the next launch.")

        phrases = list(sc.wake_phrases()) + [""] * sc.MAX_WAKE_PHRASES
        line, _name = row(
            "Activation Phrases",
            "The hands-free phrases that wake Curator to listen - up to three.\n"
            "Say one on its own to open the listening loop, or the phrase followed "
            "by a request to run it in one breath (\"hey spotify play worth it\").\n"
            "Matching ignores case, punctuation and spacing, and the last word may "
            "be plural. The built-in two also survive the mix-ups speech recognition "
            "writes (\"hey spotifi\", \"systems command\"); a custom phrase is "
            "matched as heard and is added to the recognition prompt for you, so "
            "pick words Whisper gets right. Empty rows are ignored; if all three are "
            "empty the defaults come back, so the mic can never be left with no way "
            "to wake it. Apply saves; phrase changes take effect at once and do not "
            "interrupt the mic or an open listening loop.")
        wake_box = tk.Frame(line, bg=BG)
        wake_box.pack(side="left")
        wake_vars = []
        for slot in range(sc.MAX_WAKE_PHRASES):
            var = tk.StringVar(value=phrases[slot])
            entry = tk.Entry(wake_box, textvariable=var, width=22, bg=PANEL2, fg=FG,
                             bd=0, insertbackground=FG, font=("Segoe UI", 8))
            entry.pack(side="top", pady=1)
            Tooltip(entry, f"Activation phrase {slot + 1} of {sc.MAX_WAKE_PHRASES}.\n"
                           "Say it alone to open the listening loop, or followed by a "
                           "request: \"<phrase> play worth it\". Leave it empty to use "
                           "fewer than three. Type it the way you would say it.")
            wake_vars.append(var)
        tk.Label(body, bg=BG, fg=blend(MUTED, BG, 0.75), justify="left", wraplength=300,
                 font=("Segoe UI", 7),
                 text="Empty rows are skipped  \u00b7  all empty = defaults  "
                      "\u00b7  custom phrases are recognised as said").pack(anchor="w")

        def apply() -> None:
            before_audio = listener_settings_key(self.session.config)
            try:
                device = int(device_var.get().split(" ")[0])
            except ValueError:
                device = 0
            config.update({
                "mic_device": device,
                "hold_key": by_label.get(key_var.get(), "numpad_enter"),
                "hold_key_global": bool(global_var.get()),
                "voice_threshold": int(threshold_var.get() or 900),
                "voice_silence_ms": int(silence_var.get() or 450),
                "debug_on_startup": bool(debug_var.get()),
                "auto_update": bool(auto_var.get()),
                "headless": bool(headless_var.get()),
            })
            stt = dict(config.get("local_stt") or {})
            stt.update({"enabled": True, "model": model_var.get()})
            config["local_stt"] = stt
            stored = sc.set_wake_phrases([var.get() for var in wake_vars])
            config["wake_phrases"] = stored
            for var, phrase in zip(wake_vars, stored + [""] * sc.MAX_WAKE_PHRASES):
                var.set(phrase)            # show what was actually stored (trimmed, deduped)
            sc.save_config(config)
            self.session.config.update(config)   # the listener reads session.config, not disk
            self._start_numpad_watch()      # new key takes effect immediately
            self._voice_threshold = int(config.get("voice_threshold", 900))
            mic_changed = listener_settings_key(config) != before_audio
            if mic_changed:
                self.debug("listener restart requested: mic/recognition settings changed")
                self.restart_listener()     # new device / model / threshold take effect now
                note = ("settings saved - mic restarted; listening window kept open"
                        if self._wake else "settings saved - mic restarted")
            else:
                note = "settings saved - mic kept running (no mic setting changed)"
            tip = getattr(self.mic_btn, "_tooltip", None)
            if tip is not None:
                tip.text = wake_tooltip()
            self.write(note, "info")

        bar = tk.Frame(win, bg=BG)
        bar.pack(pady=(2, 6))
        apply_btn = flat_button(bar, "Apply", command=apply, width=7, padx=3)
        Tooltip(apply_btn, "Save: writes config.json, re-arms the hold key and restarts "
                           "the listener so device/model changes take effect now.")
        close_btn = flat_button(bar, "Close", command=lambda: win.destroy(), width=7, padx=3)
        Tooltip(close_btn, "Close without saving anything else.")

        win.update_idletasks()
        panel_place(win, win.winfo_reqwidth() + 20, win.winfo_reqheight(), "right",
                    anchor=self.root)
        win.protocol("WM_DELETE_WINDOW", win.destroy)

    def open_commands(self) -> None:
        """The reference behind the Cmds button and the "commands" / "help" phrases.

        One card per group, built from VOICE_HELP, so the list can never drift
        from what the matcher actually accepts. Reopening just raises it.
        """
        if self.commands_win is not None and self.commands_win.winfo_exists():
            self.commands_win.deiconify()
            self.commands_win.lift()
            self.commands_win.focus_force()
            return
        win = tk.Toplevel(self.root)
        self.commands_win = win
        win.title("Commands")
        win.configure(bg=BG)
        win.transient(self.root)
        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=14, pady=(10, 3))
        title = tk.Label(head, text="Commands", bg=BG, fg=FG,
                         font=("Segoe UI", 13, "bold"))
        title.pack(side="left")
        chip_button(head, "\u2715", fg=ERR, hot_fg="#ff9fb0", command=win.destroy)
        attach_drag(win, head, title)
        tk.Label(win, text="Hold NUM ENTER, say one of these, release \u00b7 Esc closes",
                 bg=BG, fg=MUTED,
                 font=("Segoe UI", 8)).pack(anchor="w", padx=16, pady=(0, 8))
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        rows = [("keys", ["hold NUM ENTER to talk", "release to send",
                          "Mic = microphone on/off",
                          "Debug = live debug log on/off",
                          "Log = expand the log to 99 rows"])] + sc.voice_help()
        for index, (group, examples) in enumerate(rows):
            card = tk.Frame(body, bg=PANEL if index % 2 == 0 else PANEL2)
            card.pack(fill="x", pady=2)
            tk.Label(card, text=group.upper(), bg=card["bg"], fg=ACCENT2, anchor="nw",
                     width=10, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(10, 6), pady=7)
            tk.Label(card, text="   \u00b7   ".join(examples), bg=card["bg"], fg=FG, anchor="w",
                     justify="left", wraplength=470,
                     font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True, pady=7)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.update_idletasks()
        height = min(win.winfo_reqheight(), self.root.winfo_screenheight() - 120)
        # hugs the curator on its left: the editor hugs the right, so the two
        # panels never land on each other and neither covers the curator
        panel_place(win, 620, height, "left", anchor=self.root)
        win.lift()
        win.focus_set()               # so Esc reaches the window that was just opened

    #: What each refused player action means to a human. Spotify answers with a
    #: bare "Restriction violated" 403, which told the user nothing.
    RESTRICTION_MESSAGES = {
        "play": "Spotify won't resume right now (an ad, or the device is restricted)",
        "pause": "Spotify won't pause right now",
        "next": "Spotify won't skip forward - nothing after this track",
        "prev": "Spotify won't go back - this is the start of the playlist",
        "replay": "Spotify won't restart this track right now",
        "seek": "Spotify won't seek in this track",
        "repeat": "Spotify won't change repeat right now",
        "shuffle": "Spotify won't change shuffle right now",
        "volume": "this device won't take a volume change",
        "like": "Spotify refused the library change",
    }

    def remembered_previous(self) -> str:
        """URI of the song the app saw playing before the current one, if any."""
        current = (self._track_state or {}).get("uri") or ""
        return next((uri for uri, _title in reversed(self._track_history)
                     if uri and uri != current), "")

    def playback(self, action: str) -> None:
        """Run a player action off the UI thread; the API call takes ~0.3 s.

        `next`, `prev` and `replay` call Spotify's OWN transport first
        (`/me/player/next`, `/me/player/previous`, then a seek), so the current
        context - playlist, album, radio, autoplay - and everything queued stay
        exactly as Spotify has them. The Curator never substitutes its own pick
        for what Spotify would play next. Only when Spotify refuses `previous`
        (403 at the start of a context) do `prev`/`replay` fall back to
        replaying the remembered song by URI.
        """
        # Asking to pause what is already paused (or play what is already playing)
        # was a pointless call that Spotify sometimes refuses - answer it locally.
        if action == "play" and self._playing:
            self.events.put(("info", "already playing"))
            return
        if action == "pause" and not self._playing:
            self.events.put(("info", "already paused"))
            return
        snap = self._snap()                    # what `undo` will put back
        previous = self.remembered_previous()
        before = (self._track_state or {}).get("uri") or ""
        moved = {"ok": False}

        def run() -> None:
            try:
                self._perform(action, snap, previous, moved)
            except sc.SpotifyError as exc:
                self.events.put(("err", self.friendly_error(action, exc)))
            except sc.PlanError as exc:
                self.events.put(("err", str(exc)))
            finally:
                self.refresh_now(queue=False)

        threading.Thread(target=run, daemon=True).start()
        if action in ("next", "prev"):
            self.root.after(1500,
                            lambda: self._explain_no_change(action, before, moved))

    def _perform(self, action: str, snap: dict, previous: str, moved: dict) -> None:
        """Worker half of playback(): Spotify's own call first, fallback last.

        `prev` and `replay` go through Spotify's own `previous` so the queue and
        the play context stay intact. Only if Spotify refuses it (403 at the
        start of a context) is the remembered song played by URI - the one path
        that replaces the play context, and only because Spotify said no.
        """
        # `replay` only means "the previous song" when one is remembered;
        # with no history it falls through to a plain seek to 0 (current track).
        if action == "prev" or (action == "replay" and previous):
            try:
                if action == "prev":
                    result = sc._do("prev", self.session)     # Spotify's own previous
                else:
                    before_uri = ((sc._player_state(self.session).get("item") or {})
                                  .get("uri") or "")
                    sc._player_write(self.session, "POST", "/me/player/previous")
                    sc._player_write(self.session, "PUT", "/me/player/seek",
                                     params={"position_ms": 0})

                    def went_back() -> bool:
                        state = sc._player_state(self.session)
                        uri = (state.get("item") or {}).get("uri") or ""
                        return (uri == previous or (uri and uri != before_uri)
                                or int(state.get("progress_ms") or 0) < 1500)

                    result = sc._mark(self._replay_message(previous),
                                      sc._settles(went_back))
                self._push_undo("track", uri=snap["uri"])
                self.events.put(("ok", result))
                moved["ok"] = True
                return
            except (sc.PlanError, sc.SpotifyError) as exc:
                refused = isinstance(exc, sc.PlanError) or \
                    getattr(exc, "status", 0) == 403
                if not previous or not refused:
                    raise
                message = ("back to the earlier song" if action == "prev"
                           else self._replay_message(previous))
                self._play_track(previous, message, snap["uri"])
                moved["ok"] = True
                return
        result = sc._do(action, self.session)
        self._record_do_undo(action, snap, result)   # only once Spotify accepted it
        self.events.put(("ok", result))
        moved["ok"] = True

    def _replay_message(self, previous: str) -> str:
        title = next((t for uri, t in reversed(self._track_history)
                      if uri == previous and t), "")
        return f"replaying {title}" if title else "replaying the last song"

    def _play_track(self, uri: str, message: str, undo_uri: str | None = None) -> None:
        """Play one track by URI (the fallback when Spotify refuses `previous`).

        The track is started inside its album context (`sc._play_one_track`), not
        as a bare single-track list: the desktop client ignores the bare form,
        and an album context keeps playing after the track instead of running
        out. `undo_uri` is the track that was playing before, so `undo` can
        return to it (pass "" when nothing was playing: undo then pauses).
        """
        sc._play_one_track(self.session, uri)
        if undo_uri is not None:
            self._push_undo("track", uri=undo_uri)
        confirmed = sc._settles(lambda: sc._is_playing(self.session))
        self.events.put(("ok", sc._mark(message, confirmed)))

    @staticmethod
    def is_offline_error(exc) -> bool:
        """True when the connection itself is down (no internet / Spotify unreachable)."""
        text = str(exc)
        return ("Network error talking to Spotify" in text
                or "Could not reach Spotify" in text)

    def friendly_error(self, action: str, exc) -> str:
        """Turn Spotify's raw status text into something the user can act on."""
        status = getattr(exc, "status", 0)
        text = str(exc)
        if self.is_offline_error(exc):
            return OFFLINE_NOTE
        if status == 404:
            return "no active device - open Spotify on this PC first"
        if status == 403:
            if "Restriction" in text:
                return self.RESTRICTION_MESSAGES.get(
                    action, f"Spotify refused this action ({action})")
            if "scope" in text.lower():
                return f"Spotify needs more permissions for {action} - run: py -3 curator.py login"
        return text

    def _explain_no_change(self, action: str, before: str, moved: dict) -> None:
        """After a skip, say why nothing moved - and change nothing.

        Spotify answers some skips with 200 yet stays on the track (nothing
        queued and nothing after this track in the context). The check re-reads
        /me/player once so a slow poll cannot make a working skip look stuck.
        Whatever plays next is always Spotify's decision: no context is ever
        started from here, so the queue and autoplay stay untouched.
        """
        if not moved.get("ok") or not before:
            return                 # the request failed: its error row is already shown

        def check() -> None:
            try:
                state = self.session.request("GET", "/me/player") or {}
            except sc.SpotifyError as exc:
                self.debug(f"no-change check failed: {exc}")
                return
            if ((state.get("item") or {}).get("uri") or "") != before:
                return             # it moved - the poller was just behind
            self.events.put(("info", "nothing next - Spotify's queue ends here"
                             if action == "next" else "nothing before this track"))

        threading.Thread(target=check, daemon=True).start()

    def strip_wake(self, phrase: str) -> "str | None":
        """Text after a wake phrase, or None when one was not spoken.

        "system command play [SONG]" -> "play [SONG]"; the phrase alone -> "".
        Any configured activation phrase works the same way (Settings ->
        Activation Phrases; defaults "system command" and "hey spotify"). All the
        matching - the configured phrases, "system commands", a comma between the
        words and, for the built-in pair, the sound-alikes recognition actually
        writes ("hey spotifi", "hey spot if I", "a spotify", a clipped "spotify
        ...") - lives in `sc.split_wake`; punctuation around the phrase is trimmed.
        """
        parts = sc.split_wake(phrase)
        return None if parts is None else parts[1]

    def set_voice(self, on: bool) -> None:
        """Voice activation on/off (the Mic button): listen for a wake phrase hands-free.

        On: the listener goes hands-free (control "arm") and waits for the
        activation phrase only. Off: any open input window closes and the listener
        is back to push-to-talk only (control "idle"). Not saved - every launch
        starts with voice activation on.
        """
        if on == self._voice_on:
            return
        self._voice_on = on
        if not on:
            self.set_wake(False, "")             # silent: the mic-off line says it all
        self._write_control("arm" if on else "idle")
        self._sync_mic_btn()
        self.write(f"mic on - say {wake_say()} then your command" if on
                   else "mic off - push-to-talk only", "info")

    def set_wake(self, on: bool, note: "str | None" = None) -> None:
        """Open or close the hands-free input window.

        Open: whatever is heard is the request itself for LISTEN_SECONDS; each
        request heard (and speech above the wake level) pushes the deadline out,
        and the listener gets `levels` so it streams mic levels for the ring.
        Closed: back to standby - `quiet` stops that stream while the listener
        keeps watching for a wake phrase ("system command" or "hey spotify").
        """
        if on == self._wake:
            return
        self._wake = on
        self._listen_until = time.monotonic() + LISTEN_SECONDS if on else 0.0
        self._write_control("levels" if on else "quiet")
        if note is None:
            note = WAKE_NOTE if on else ""
        if on:
            # "Loop Closed" only closes a loop that wrote "Loop Opened": a
            # one-breath wake ("system command play") opens quietly, so it
            # closes quietly too - no orphan "Loop Closed" row.
            self._wake_announced = bool(note)
        self.debug(f"hands-free window {'OPEN' if on else 'CLOSED'} ({note or 'silent'})")
        if note:
            self.write(note, "info")
        if not on:
            self._wake_announced = False
        self._sync_mic_btn()

    def wake_up(self, announce: bool = True) -> None:
        """Activation ("system command" or "hey spotify"): open the hands-free input window.

        Heard hands-free, typed or sent with the hold key. Turns voice activation
        on if it was off (Mic amber), opens the input window for LISTEN_SECONDS -
        never a window on screen. "system command next" / "hey spotify next"
        opens it quietly: the request itself is the feedback.
        """
        if not self._voice_on:
            self.set_voice(True)
        if self._wake_clip_at:
            self.debug(f"wake response: {1000 * (time.monotonic() - self._wake_clip_at):.0f} ms "
                       f"after clip ready")
            self._wake_clip_at = 0.0
        if not self._wake:
            self.set_wake(True, WAKE_NOTE if announce else "")
        else:
            self._listen_until = time.monotonic() + LISTEN_SECONDS
            self.debug(f"activation again: hands-free window extended to {LISTEN_SECONDS:.0f} s")
            if announce:
                self._wake_announced = True
                self.write(WAKE_NOTE, "info")

    def restart_listener(self) -> None:
        """Drop the current listener and start one with the right mode.

        Waits for the old process to actually exit: starting the replacement while
        the old one is still alive gave two listeners on one control file, and
        every utterance was then transcribed (and acted on) twice.
        """
        self.debug("restarting listener")
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001 - never block a restart on a dead pid
                pass
        self.listening = False
        self._mic_ready = False
        self._mic_retries = 0
        self._user_idled = False
        self.start_voice()

    # ------------------------------------------------------------------ undo
    def _snap(self) -> dict:
        """Player state right before an action, so `undo` can put it back."""
        state = self._track_state or {}
        return {
            "uri": state.get("uri") or "",
            "position": int(self._elapsed_ms()),
            "volume": self._volume,
            "repeat": self._repeat_state,
            "shuffle": self._shuffle_state,
        }

    def _push_undo(self, kind: str, **data) -> None:
        """Remember one action for `undo`; only the newest UNDO_STEPS are kept."""
        with self._undo_lock:
            self._undo.append({"kind": kind, **data})
            del self._undo[:-UNDO_STEPS]

    def _record_do_undo(self, action: str, snap: dict, result: str = "") -> None:
        """Turn a plain `_do` action into its undo entry.

        A like / unlike that changed nothing ("already liked", "wasn't in liked
        songs") is not remembered: undoing it would reverse a state the user
        had before the command, not something the command did.
        """
        if result.startswith((sc.LIKED_ALREADY, sc.LIKED_ABSENT)):
            return
        if action in ("play", "pause"):
            self._push_undo(action)
        elif action in ("like", "unlike"):
            self._push_undo(action, uri=snap["uri"])
        elif action in ("volup", "voldown"):
            self._push_undo("volume", volume=snap["volume"])
        elif action in ("shuffleon", "shuffleoff"):
            self._push_undo("shuffle", shuffle=snap["shuffle"])
        elif action == "next":
            self._push_undo("track", uri=snap["uri"])
        elif action == "replay":
            self._push_undo("seek", pos=snap["position"])
        elif action == "skipqueued":
            self._push_undo("skipqueued", uri=sc._LAST_QUEUED.get("uri") or "",
                            label=sc._LAST_QUEUED.get("label") or "that song")

    def undo_last_action(self) -> str:
        """Reverse the last action (up to UNDO_STEPS back), not just the track.

        Each kind has an exact inverse: play<->pause, like<->unlike; volume,
        repeat, shuffle and seek put their old value back; anything that changed
        the track replays the song that was on before (by URI - Spotify refuses
        `previous` at the start of a context); a queue command unqueues what it
        added. Spotify cannot delete a queued song, so one playing right now is
        skipped at once and one still waiting is skipped the moment it starts
        (_cancel_on_play).
        """
        with self._undo_lock:
            if not self._undo:
                raise sc.PlanError(
                    f"nothing left to undo - undo remembers the last {UNDO_STEPS} actions")
            entry = self._undo.pop()
        kind = entry.get("kind", "")
        session = self.session
        if kind == "play":
            sc._player_write(session, "PUT", "/me/player/pause")
            return "undone - paused"
        if kind == "pause":
            sc._do("play", session)
            return "undone - playing"
        if kind in ("like", "unlike"):
            uri = entry.get("uri") or sc._require_track(session)
            if kind == "like":
                ok = sc._write_liked(session, [uri], False)
                return sc._mark("undone - removed from liked", ok)
            ok = sc._write_liked(session, [uri], True)
            return sc._mark("undone - liked again", ok)
        if kind == "track":
            uri = entry.get("uri") or ""
            if not uri:
                sc._player_write(session, "PUT", "/me/player/pause")
                return "undone - paused (nothing was playing before)"
            try:
                # Spotify's own previous keeps the queue and context intact;
                # only a refusal (start of a context) replays the URI instead.
                sc._player_write(session, "POST", "/me/player/previous")
                return "undone - back to the earlier song"
            except sc.SpotifyError as exc:
                if getattr(exc, "status", 0) != 403:
                    raise
            sc._play_one_track(session, uri)      # album context: keeps playing
            return "undone - back to the earlier song"
        if kind == "queue":
            return self._undo_queue(entry)
        if kind == "skipqueued":
            uri = entry.get("uri") or ""
            label = entry.get("label") or "that song"
            if not uri:
                raise sc.PlanError("nothing to re-queue")
            sc._queue_uris(session, [uri])
            return f"undone - re-queued {label}"
        if kind == "seek":
            target = max(0, int(entry.get("pos") or 0))
            sc._player_write(session, "PUT", "/me/player/seek", params={"position_ms": target})
            return f"undone - back to {sc._mmss(target)}"
        if kind == "volume":
            return "undone - " + sc._set_volume(session, int(entry.get("volume") or 50))
        if kind == "repeat":
            return "undone - " + sc._repeat(session, entry.get("repeat") or "off")
        if kind == "shuffle":
            on = bool(entry.get("shuffle"))
            sc._player_write(session, "PUT", "/me/player/shuffle",
                             params={"state": "true" if on else "false"})
            return "undone - shuffle " + ("on" if on else "off")
        raise sc.PlanError("nothing to undo")

    def _undo_queue(self, entry: dict) -> str:
        """Unqueue what a queue command added (see undo_last_action)."""
        uris = list(entry.get("uris") or [])
        label = entry.get("label") or "queued song"
        skipped, pending = sc.unqueue_tracks(self.session, uris)
        if not skipped and not pending:
            raise sc.PlanError(
                f"nothing to unqueue - {label} already played or left the queue")
        self._skip_guard.update(skipped)       # not the user's own skips
        self._cancel_on_play.update(pending)   # skipped the moment they start
        if len(uris) == 1:
            if skipped:
                return f"undone - skipped {label}"
            return f"undone - {label} will be skipped when it starts"
        parts = []
        if skipped:
            parts.append(f"{len(skipped)} skipped now")
        if pending:
            parts.append(f"{len(pending)} will be skipped when they start")
        return "undone - " + ", ".join(parts)

    def _undo_skip(self, uri: str) -> None:
        """Skip a track an `undo` removed from the queue, the moment it starts."""
        try:
            sc._player_write(self.session, "POST", "/me/player/next")
            self.debug(f"undo skip: skipped {uri}")
        except sc.SpotifyError as exc:
            self.debug(f"undo skip failed: {exc}")
            self.events.put(("err", self.friendly_error("next", exc)))

    def _run_player(self, run, action: str) -> None:
        """Run one Spotify write for a toolbar / header button, off the UI thread.

        Same contract as playback(): the API call takes ~0.3 s, so it runs in a
        worker, reports through the events queue (a ✓/✗ read-back message or a
        friendly error) and wakes the poller so the buttons catch up at once.
        """
        def worker() -> None:
            try:
                self.events.put(("ok", run(self.session)))
            except sc.SpotifyError as exc:
                self.events.put(("err", self.friendly_error(action, exc)))
            except sc.PlanError as exc:
                self.events.put(("err", str(exc)))
            finally:
                self.refresh_now(queue=False)

        threading.Thread(target=worker, daemon=True).start()

    def toggle_shuffle(self) -> None:
        """Shuffle button: flips shuffle, undoable like the `shuffle on/off` command."""
        target = "shuffleoff" if self._shuffle_state else "shuffleon"
        snap = self._snap()

        def run(session) -> str:
            result = sc._do(target, session)
            self._record_do_undo(target, snap, result)
            return result

        self._run_player(run, "shuffle")

    # Repeat cycles in the order Spotify itself uses: off -> all -> one.
    REPEAT_ORDER = ("off", "context", "track")

    def cycle_repeat(self) -> None:
        """Repeat button: off -> all (context) -> one (track) -> off, undoable."""
        current = self._repeat_state if self._repeat_state in self.REPEAT_ORDER else "off"
        mode = self.REPEAT_ORDER[(self.REPEAT_ORDER.index(current) + 1) % len(self.REPEAT_ORDER)]
        snap = self._snap()

        def run(session) -> str:
            result = sc._repeat(session, mode)
            self._push_undo("repeat", repeat=snap["repeat"])
            return result

        self._run_player(run, "repeat")

    def toggle_mute(self) -> None:
        """M button: mute (volume 0) when there is sound, otherwise restore it."""
        on = self._volume > 0
        snap = self._snap()

        def run(session) -> str:
            result = sc._mute(session, on)
            self._push_undo("volume", volume=snap["volume"])
            return result

        self._run_player(run, "volume")

    def _sync_transport(self) -> None:
        """Mirror the poller's player state on the transport + volume controls.

        Grey out a skip Spotify forbids (it would 403), light shuffle / repeat
        (repeat-one swaps the icon), and repaint the header volume + M button.
        """
        if getattr(self, "prev_btn", None) is not None:
            self.prev_btn.set_enabled(self._allow_prev)
            self.next_btn.set_enabled(self._allow_next)
        if getattr(self, "shuffle_btn", None) is not None:
            self.shuffle_btn.set_lit(self._shuffle_state)
        if getattr(self, "repeat_btn", None) is not None:
            mode = self._repeat_state if self._repeat_state in self.REPEAT_ORDER else "off"
            self.repeat_btn.set_icon("repeat-one" if mode == "track" else "repeat")
            self.repeat_btn.set_lit(mode != "off")
        self._sync_volume_ui()

    def _sync_volume_ui(self) -> None:
        """Header readout: XX% next to the M button, which lights when muted."""
        if getattr(self, "vol_label", None) is None:
            return
        volume = max(0, min(100, int(self._volume)))
        muted = volume == 0
        if (volume, muted) == getattr(self, "_volume_ui_state", None):
            return                       # the poller saw no change: leave the widgets alone
        self._volume_ui_state = (volume, muted)
        self.vol_label.configure(text=f"{volume}%", fg=WARN if muted else MUTED)
        resting = blend(WARN, PANEL2, 0.30) if muted else button_face()
        self.vol_btn._resting_bg = resting           # noqa: SLF001 - see pressable()
        self.vol_btn.configure(bg=resting, fg=WARN if muted else MUTED,
                               activebackground=pressed_shade(resting))

    def toggle_playing(self) -> None:
        """Play/pause button: acts on the state the poller last reported."""
        self.playback("pause" if self._playing else "play")

    def _sync_play_btn(self) -> None:
        """Pause icon while playing, play icon while paused."""
        if getattr(self, "play_btn", None) is None:
            return
        self.play_btn.set_icon("pause" if self._playing else "play")

    def set_status(self, text: str, colour: str = MUTED) -> None:
        if text != self._status_text[0]:
            self.debug(f"status: {text!r}")
        self._status_text = (text, colour)
        # the red ring now says "listening"; anything else keeps its own word
        self.status.configure(text="" if text == "listening" else text, fg=colour)
        self._sync_mic_btn()
        self._draw_dot(0)

    def _tick_mic(self) -> None:
        """Keep the microphone healthy without announcing a listening state.

        Voice only happens while numpad Enter is held, so a quiet window is the
        normal state and there is nothing to print. This tick only reports the
        odd states (recording, still starting, dead) and retries a listener that
        is not up or died - e.g. a headset re-plugged mid-session - up to
        MIC_RETRIES attempts.
        """
        dead_mic = self._mic_off and not self.listening
        if self._holding:
            self.status.configure(text="Recording", fg=DOT)
        elif not self._mic_ready and not dead_mic:
            self.status.configure(text="Mic Starting\u2026", fg=WARN)
        elif dead_mic:
            text = ("Mic off \u00b7 click Mic" if self._mic_retries >= MIC_RETRIES
                    else "Mic off \u00b7 typing still works")
            self.status.configure(text=text, fg=WARN)
        else:
            # back to whatever the app last said - usually nothing at all
            self.set_status(*self._status_text)
        self.root.after(1000, self._tick_mic)     # reschedule first: never die here
        if (not self.listening and not self._connecting and not self._user_idled
                and self.proc is None and self._mic_retries < MIC_RETRIES
                and time.time() - self._connect_failed_at > 4):
            self.start_voice()

    # ------------------------------------------------------------ borderless
    def _reveal(self) -> None:
        """Show the finished window: borderless, final size, centred, fading in.

        The window was built withdrawn and transparent, so nothing default-sized
        or white was ever on screen. Revealing it here - frame stripped, exact
        theme rect re-applied, backdrop painted - means the very first frame is
        the final one, and only its opacity changes while it fades in.
        """
        if self.headless:
            return
        try:
            if not self.root.winfo_exists():
                return
            self.root.deiconify()          # maps it invisible: alpha is still 0
            self.root.update_idletasks()
        except tk.TclError:
            return
        if BORDERLESS:
            try:
                strip_frame(self.root)
            except Exception:  # noqa: BLE001 - borderless is cosmetic
                pass
        try:
            place(self.root, WINDOW, position=self.theme.get("position", "center"),
                  last=(self.theme.get("last_x", -1), self.theme.get("last_y", -1)))
        except Exception:  # noqa: BLE001 - keep revealing at whatever size it has
            pass
        self._apply_log_rows()
        if self._log_expanded:
            self._grow_log()
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return
        self._refresh_stage()              # paint the backdrop before it shows
        self._fit_soon()                   # titles fit the real width, not the pre-map one
        try:
            self.root.lift()
        except tk.TclError:
            pass
        self.entry.focus_set()
        self._fade_in(0.0)

    def _fade_in(self, alpha: float) -> None:
        """Bring the revealed window in: alpha 0 -> 1, FADE_IN_STEPS steps."""
        if self.headless or self._quitted:
            return
        nxt = min(1.0, alpha + 1.0 / FADE_IN_STEPS)
        try:
            self.root.attributes("-alpha", nxt)
        except tk.TclError:
            return
        if nxt < 1.0:
            self.root.after(FADE_IN_MS, lambda: self._fade_in(nxt))

    def _go_borderless(self) -> None:
        """Drop the OS title bar and resize frame, keeping the taskbar button.

        overrideredirect() would also remove the taskbar entry, so the styles are
        stripped directly instead: no caption, no thick frame, still minimisable.
        """
        if not BORDERLESS or self.headless:
            return
        try:
            if not strip_frame(self.root):
                # already borderless (a rebuild re-schedules this): nothing to do,
                # and re-placing here would move the window after a live Preview
                return
            # the frame's pixels went to the client area: re-issue the exact rect
            place(self.root, WINDOW, position=self.theme.get("position", "center"),
                  last=(self.theme.get("last_x", -1), self.theme.get("last_y", -1)))
            log_focus("window is borderless")
            self._apply_log_rows()        # place() reset to WINDOW (5-row baseline)
            if self._log_expanded:
                self._grow_log()          # place() dropped back to the compact size
        except Exception as exc:  # noqa: BLE001
            log_focus(f"borderless failed: {exc}")

    def minimize(self) -> None:
        """Header button: minimise to the taskbar (the OS button is gone)."""
        try:
            self.root.iconify()
        except Exception:  # noqa: BLE001
            pass

    def _drag_start(self, event) -> None:
        self._drag_offset = (event.x_root - self.root.winfo_rootx(),
                             event.y_root - self.root.winfo_rooty())
        self._drag_last = 0.0

    def _drag_move(self, event) -> None:
        """Move the window while dragging the header.

        Moving through Win32 with SWP_NOCOPYBITS rather than wm geometry: the
        default move copies the old client pixels into the new position, and Tk
        does not repaint the parts it thinks are unchanged, which left a trail
        of stale pixels (the smearing). Forcing the client to be invalidated
        makes it repaint every move. Moves are also capped at ~80/s, because
        a mouse can fire far more motion events than the window can paint.
        """
        offset = getattr(self, "_drag_offset", None)
        if not offset:
            return
        now = time.monotonic()
        if now - getattr(self, "_drag_last", 0.0) < 0.012:
            return
        self._drag_last = now
        move_window(self.root, event.x_root - offset[0], event.y_root - offset[1])

    def _drag_end(self, event=None) -> None:
        """Finish the drag.

        Tk is deliberately not told the new position: wm geometry re-issues the
        size along with the move, and the frame metrics it remembers for this
        borderless window add ~16 px of width. The position is read back from
        Windows on the next drag, and anything that places the window (theme
        change, restart) recomputes an absolute spot anyway.
        """
        self._drag_offset = None
        if self.headless:
            return
        try:
            x, y, _w, _h = window_rect(self.root)
        except Exception:  # noqa: BLE001 - remembering the spot is best-effort
            return
        if (int(self.theme.get("last_x", -1)), int(self.theme.get("last_y", -1))) != (x, y):
            self.theme["last_x"], self.theme["last_y"] = int(x), int(y)
            if self._editor_pending is not None:
                self._editor_pending["last_x"], self._editor_pending["last_y"] = int(x), int(y)
            try:
                save_appearance(self.theme)
            except Exception:  # noqa: BLE001
                pass

    def _focus_entry(self, event=None) -> None:
        """Keep the input box focused whenever the window itself takes focus."""
        if event is None or event.widget is self.root:
            log_focus(f"window focused -> caret to input (event={getattr(event, 'widget', None)!r})")
            self.entry.focus_set()
            self._sync_motion()

    def _entry_key(self, event=None) -> None:
        """Log keystrokes that arrive while another window is foreground."""
        if event is not None and not foreground_is(self.root):
            log_focus(f"KEY {event.keysym!r} arrived while another window was foreground")

    # --------------------------------------------------------------- voice
    def listen_click(self) -> None:
        """A deliberate start, so it gets a fresh retry budget."""
        self._mic_retries = 0
        self.start_voice()

    # ------------------------------------------------------- push to talk
    def _start_numpad_watch(self) -> None:
        """Install (or re-install) the hold-key hook from the current config."""
        try:
            import ctypes

            hwnd = (int(ctypes.windll.user32.GetParent(int(self.root.winfo_id())))
                    or int(self.root.winfo_id()))
        except Exception as exc:  # noqa: BLE001
            log_focus(f"hold-key hook: no window handle ({exc})")
            return
        config = sc.load_config()
        choice = str(config.get("hold_key") or "numpad_enter")
        vk, extended, _label = sc.HOLD_KEYS.get(choice, sc.HOLD_KEYS["numpad_enter"])
        previous = getattr(self, "_numpad", None)
        if previous is not None:
            previous.stop()                     # the old key must stop working
        # Headless has no focused window, so the hold key has to work from any app.
        foreground_only = not (bool(config.get("hold_key_global")) or self.headless)
        self._numpad = HoldKeyWatch(hwnd, self._keys, vk=vk, extended=extended,
                                    foreground_only=foreground_only)
        self._numpad.start()

    def _pump_keys(self) -> None:
        """Drain the hook queue on the Tk thread; the hook itself never calls Tk."""
        if not self.root.winfo_exists():
            return                      # window closed: stop rescheduling
        try:
            while True:
                if self._keys.get_nowait() == "down":
                    self._hold_start()
                else:
                    self._hold_end()
        except queue.Empty:
            pass
        self._pump_after = self.root.after(20, self._pump_keys)

    def _hold_start(self) -> None:
        """Numpad Enter down: start an empty clip and record until it is released."""
        if self._holding:
            return                       # auto-repeat while the key is held
        if self.proc is None or self.proc.poll() is not None:
            self.proc = None
            self.listen_click()          # no listener: start one, this press is lost
            return
        if not self._mic_ready:
            # the listener is still compiling; a control file written now would be
            # overwritten by the release, so wait for READY instead
            self._hold_pending = True
            self.set_status("Mic starting \u00b7 hold again in a moment", WARN)
            return
        self._holding = True
        self._user_idled = False
        self._mic_off = False
        self.listening = True            # 'hold' re-opens a released mic itself
        self.debug("push-to-talk: key down, recording")
        self._write_control("hold")
        self.set_status("Recording", DOT)

    def _hold_end(self) -> None:
        """Numpad Enter released: hand the held clip over for recognition."""
        self._from_hold_at = time.monotonic()   # this clip bypasses the wake filter
        if self._hold_pending:
            self._hold_pending = False    # released before the listener was ready
            return
        if not self._holding:
            return
        self._holding = False
        self.debug("push-to-talk: key up, sending the clip")
        self._write_control("send")
        self.set_status("listening", OK)

    def _write_control(self, text: str) -> None:
        """Tell the listener to pause, resume, hold, send, arm or idle."""
        try:
            self.control.write_text(text, encoding="utf-8")
            self.debug(f"listener control -> {text}")
        except OSError as exc:  # noqa: BLE001
            self.debug(f"listener control '{text}' failed: {exc}")
            self.set_status(f"Mic control failed \u00b7 {exc}", ERR)

    def _focus_out(self, _event=None) -> None:
        """Leaving the window must end a hold, or the mic would record forever."""
        log_focus("window lost focus")
        if self._holding:
            self._hold_end()
        self._sync_motion()

    def toggle_mic(self) -> None:
        """The Mic button: voice activation off/on - listening for a wake phrase."""
        self.set_voice(not self._voice_on)


    def _sync_mic_btn(self) -> None:
        """Lit and accent-coloured while listening, quiet amber when it is off."""
        if getattr(self, "mic_btn", None) is None:
            return
        resting = blend(ACCENT2, PANEL2, 0.25) if self._voice_on else button_face()
        self.mic_btn._resting_bg = resting           # noqa: SLF001 - see pressable()
        self.mic_btn.configure(bg=resting, fg=ACCENT2 if self._voice_on else WARN,
                               activebackground=pressed_shade(resting))

    def start_voice(self) -> None:
        """Kick the listener off in a worker thread.

        Building the listener touches the audio device, and with a headset off
        that call can take seconds - doing it here used to freeze the whole
        window, which made typing look broken.
        """
        with self._voice_lock:
            if self.listening or self.proc is not None or self._connecting:
                return
            self._connecting = True
        self._mic_ready = False
        self._user_idled = False          # an explicit Listen overrides an earlier Idle
        self.set_status("Connecting Mic", WARN)
        threading.Thread(target=self._connect_voice, daemon=True).start()

    def _connect_voice(self) -> None:
        cfg = self.session.config
        try:
            self.control.unlink(missing_ok=True)   # never let a stale command fire
        except OSError:
            pass
        local = bool((cfg.get("local_stt") or {}).get("enabled"))
        cloud = bool((cfg.get("cloud_stt") or {}).get("api_key"))
        self._voice_threshold = int(cfg.get("voice_threshold", 900))
        self.debug(f"listener start: device={int(cfg.get('mic_device', 0))} "
                   f"threshold={self._voice_threshold} local_stt={local} cloud_stt={cloud}")
        try:
            proc = sc._start_listener(
                int(cfg.get("mic_device", 0)),
                auto=False,               # hands-free via the "arm" control while listening
                control=self.control,
                threshold=self._voice_threshold,
                silence_ms=int(cfg.get("voice_silence_ms", 450)),
                min_speech_ms=int(cfg.get("voice_min_speech_ms", 150)),
                buffer_seconds=int(cfg.get("voice_buffer_seconds", 8)),
                emit_wav=local or cloud,
            )
        except Exception as exc:  # noqa: BLE001
            self._connecting = False
            self._mic_off = True
            self.debug(f"listener failed to start: {type(exc).__name__}: {exc}")
            self._mic_retries += 1
            self._connect_failed_at = time.time()
            message = f"listener failed: {exc}"
            if message != self._last_mic_error:      # retries must not spam the log
                self._last_mic_error = message
                self.events.put(("err", message))
            self.events.put(("state", ("Mic off \u00b7 typing still works", WARN)))
            return
        self._connecting = False
        self.proc = proc
        self.listening = True
        self._mic_off = False
        self._mic_retries = 0
        self.debug(f"listener started (pid {getattr(proc, 'pid', '?')})")
        self.events.put(("state", ("listening", OK)))
        self.read_listener(proc)

    def read_listener(self, proc) -> None:
        for raw in proc.stdout:
            line = raw.strip()
            if line.startswith("ERROR="):
                message = line[6:].strip()
                self.debug(f"listener error: {message}")
                if "already running" in message:
                    # A stray listener from an earlier run holds the mic. Ask it to
                    # stand down (control file "quit") and retry, rather than
                    # printing the same red line on every retry.
                    try:
                        self.control.write_text("quit", encoding="utf-8")
                    except OSError:
                        pass
                    self.events.put(("info", "stray listener found - reclaiming the mic"))
                else:
                    self.events.put(("err", message))
                continue
            if line == "READY":
                self._mic_ready = True      # commands are only safe from here on
                self.debug(f"listener READY (voice_on={self._voice_on})")
                if self._voice_on:          # (re)started: listen for "system command"
                    self._write_control("levels" if self._wake else "arm")
                    if self._wake:
                        # A settings-driven restart must not swallow the rest of
                        # an open listening window: give it a fresh full window.
                        self._listen_until = time.monotonic() + LISTEN_SECONDS
                        self.debug("hands-free window refreshed after listener start")
                self.set_status(*self._status_text)   # drop "mic starting..." at once
                if self._hold_pending:      # key went down during startup
                    self._hold_pending = False
                    self._hold_start()
                continue
            if not line or line in ("END", "PAUSED", "RESUMED"):
                continue
            if line.startswith("LEVEL="):
                text = line[6:].strip()
                if text.isdigit():
                    self.events.put(("level", int(text)))
                continue
            if line.startswith("WAV="):
                clip = Path(line[4:].strip())
                self._wake_clip_at = time.monotonic()
                # Hotwords bias the recognizer towards the user's song titles,
                # which helps a request but hurts the wake phrase: in standby the
                # only valid input is "system command" / "hey spotify", so the
                # prompt ends on those words instead of on song titles.
                sent_with_key = self._holding or (time.monotonic() - self._from_hold_at < 8)
                hotwords = self._hotwords() if (self._wake or sent_with_key) else ""
                try:
                    clip_seconds = max(0.0, (clip.stat().st_size - 44) / 32000)
                except OSError:
                    clip_seconds = 0.0
                self.debug(f"clip {clip.name} ({clip_seconds:.2f} s): transcribing "
                           f"(hotwords {len(hotwords)} chars)")
                started_clip = time.monotonic()
                spoken = (sc._local_transcribe(clip, self.session.config, hotwords)
                          or sc._cloud_transcribe(clip, self.session.config, hotwords))
                self.debug(f"clip {clip.name}: transcribed in "
                           f"{time.monotonic() - started_clip:.2f} s -> {spoken!r}")
                if spoken:
                    self.handle(spoken, background=True)
                else:
                    self.debug(f"clip {clip.name}: no speech recognised")
                    if time.monotonic() - self._from_hold_at < 8:
                        # push-to-talk on an empty clip (key held silently) must say so
                        self.events.put(("info", "heard nothing"))
                continue
            if line.startswith("DICT="):
                line = line[5:].strip()
                self.debug(f"dictation heard: {line!r}")
            if not line or not plausible_speech(line):
                continue                      # diagnostics, not speech
            self.handle(line, background=True)
        self.debug("listener stopped (its output closed)")
        self.events.put(("off", ("mic off \u00b7 typing still works", WARN)))

    def handle(self, phrase: str, explicit: bool = False, background: bool = False) -> None:
        """Classify one utterance, then run it as a command.

        `explicit` marks input the user typed or sent with the push-to-talk key.
        `background` hands the recognised request to the command worker instead of
        running it on this thread: voice clips must never block the listener's
        reader thread (a Spotify call retrying a rate limit once froze every
        following "system command").

        While the hands-free input window is open, whatever is heard IS the request
        - the catchphrase is optional and stripped if it is there. In standby only
        a wake phrase ("system command ..." or "hey spotify ...") is acted on: on
        its own it opens the input window, with a request it opens it and runs the
        request. The two phrases are interchangeable. Other standby speech is ignored
        and not even logged. Commands card = the Cmds button, or `commands` / `help`.
        """
        from_hold = explicit or (time.monotonic() - self._from_hold_at < 8)
        self._from_hold_at = 0.0
        activated = False
        self.debug(f"heard {phrase!r} (explicit={explicit} background={background} "
                   f"from_hold={from_hold} wake={self._wake} voice_on={self._voice_on})")
        if from_hold:
            # typed or push-to-talk: a direct request; a leading catchphrase is stripped
            parts = sc.split_wake(phrase)
            if parts is not None and not parts[0]:        # the wake phrase starts it
                stripped = parts[1]
                if not stripped:
                    self.debug("activation phrase: opening the hands-free window")
                    self.events.put(("wakeup", True))   # one row: "Loop Opened - Listening"
                    return
                phrase = stripped
        elif self._wake:
            # hands-free input window open: the request is spoken as-is
            stripped = self.strip_wake(phrase)
            if stripped is not None:
                if not stripped:
                    self.debug("activation phrase again: hands-free window stays open")
                    self.events.put(("wakeup", True))   # one row: "Loop Opened - Listening"
                    return
                phrase = stripped
        else:
            # standby: "system command" / "hey spotify" is the activation voice command
            stripped = self.strip_wake(phrase)
            if stripped is None:
                self.debug("standby: ignored (not a wake phrase)")
                return                     # not for the mic: ignored, not even logged
            if not stripped:
                self.debug("activation phrase: opening the hands-free window")
                self.events.put(("wakeup", True))   # one row: "Loop Opened - Listening"
                return
            phrase = stripped
            activated = True               # "system command <request>": activate as well
            self.debug(f"activation phrase + request: {phrase!r}")
        self.events.put(("heard", phrase))
        self.events.put(("history", phrase))
        if activated:
            self.events.put(("wakeup", False))   # quiet: the request itself is the feedback
        if background:
            self._cmd_queue.put(phrase)    # the command worker runs it in order
            self.debug(f"queued for the command worker: {phrase!r} "
                       f"(waiting {self._cmd_queue.qsize()})")
            return
        self.run_command(phrase)

    def _command_worker(self) -> None:
        """Run voice-requested commands one at a time, off the listener thread."""
        while True:
            phrase = self._cmd_queue.get()
            self.run_command(phrase)

    def run_command(self, phrase: str) -> None:
        """Execute one classified request; failures land in the log, never raise."""
        self.debug(f"run: {phrase!r}")
        try:
            self._handle(phrase)
        except Exception as exc:  # noqa: BLE001 - a worker must never fail silently
            self.debug(f"command raised: {type(exc).__name__}: {exc}")
            self.events.put(("err", f"{type(exc).__name__}: {exc}"))
        finally:
            self.refresh_now()             # show the result without waiting


    def _handle(self, phrase: str) -> None:
        action = sc._match_phrase(phrase)
        self.debug(f"matched {phrase!r} -> {action!r}")
        if self.pending:
            wanted, self.pending = self.pending, None
            if phrase.strip().lower().startswith(("confirm", "yes", "do it")):
                action = wanted
            else:
                self.events.put(("err", f"cancelled {wanted}"))
                return
        if action in ("close", "skipqueued", "clearqueue") and \
                self.session.config.get("confirm_destructive", True):
            self.pending = action
            self.events.put(("info", f"say 'confirm' to {action}"))
            return
        if action is not None:
            self.events.put(("listened", None))   # a real request: keep the window open
        if action is None:
            # not a command: try the user's own library before giving up
            found = sc._collection_lookup(phrase)
            if found:
                uri, label = found
                self.events.put(("listened", None))
                snap = self._snap()
                try:
                    sc._play_one_track(self.session, uri)
                    self._push_undo("track", uri=snap["uri"])
                    self.events.put(("ok", f"playing {label} (your library)"))
                except (sc.SpotifyError, sc.PlanError) as exc:
                    self.events.put(("err", self.friendly_error("play", exc)
                                     if isinstance(exc, sc.SpotifyError) else str(exc)))
            else:
                self.events.put(("info", "no action"))
            return
        if action == "close":
            self.events.put(("close", None))
            return
        try:
            snap = self._snap()                # player state before this action
            if action == "player":
                self.poll_player(once=True)
                self.events.put(("ok", "now playing refreshed"))
            elif action.startswith("play:"):
                self.events.put(("ok", sc._play_named(self.session, action[5:])))
                self._push_undo("track", uri=snap["uri"])
            elif action.startswith("song:"):
                self.events.put(("ok", sc._play_song(self.session, action[5:])))
                self._push_undo("track", uri=snap["uri"])
            elif action.startswith("queueplaylist:"):
                self.events.put(("ok", sc._queue_context(self.session, "playlist", action[14:])))
                self._push_undo("queue", uris=list(sc._LAST_QUEUED.get("batch") or []),
                                label=f"playlist {action[14:]}")
            elif action.startswith("queueartist:"):
                self.events.put(("ok", sc._queue_context(self.session, "artist", action[12:])))
                self._push_undo("queue", uris=list(sc._LAST_QUEUED.get("batch") or []),
                                label=f"artist {action[12:]}")
            elif action.startswith("queue:"):
                self.events.put(("ok", sc._queue_song(self.session, action[6:])))
                self._push_undo("queue", uris=list(sc._LAST_QUEUED.get("batch") or []),
                                label=sc._LAST_QUEUED.get("label") or action[6:])
            elif action.startswith("seek:"):
                self.events.put(("ok", sc._seek(self.session, int(action[5:]) * 1000)))
                self._push_undo("seek", pos=snap["position"])
            elif action.startswith("repeat:"):
                self.events.put(("ok", sc._repeat(self.session, action[7:])))
                self._push_undo("repeat", repeat=snap["repeat"])
            elif action.startswith("volset:"):
                self.events.put(("ok", sc._set_volume(self.session, int(action[7:]))))
                self._push_undo("volume", volume=snap["volume"])
            elif action.startswith("mute:"):
                self.events.put(("ok", sc._mute(self.session, action[5:] == "1")))
                self._push_undo("volume", volume=snap["volume"])
            elif action.startswith(("album:", "artist:")):
                kind, _, name = action.partition(":")
                self.events.put(("ok", sc._play_context_search(self.session, kind, name)))
                self._push_undo("track", uri=snap["uri"])
            elif action.startswith("mix:"):
                parts = action[4:].split("|")
                seed = parts[0].strip()
                count = next((int(p) for p in parts[1:] if p.isdigit()), 20)
                if "playlist" in parts[1:]:
                    # a created playlist cannot be deleted by this app - not undoable
                    self.events.put(("ok", sc.build_mix(self.session, seed, count)))
                else:
                    self.events.put(("ok", sc.queue_mix(self.session, seed, count)))
                    self._push_undo("queue", uris=list(sc._LAST_QUEUED.get("batch") or []),
                                    label=f"songs like {seed}")
            elif action == "history":
                rows = sc.recent_plays(8)
                if not rows:
                    self.events.put(("info", "no plays logged yet - run: py -3 curator.py sync"))
                for row in rows:
                    self.events.put(("info", sc.describe_play(row)))
            elif action == "undo":
                self.events.put(("ok", self.undo_last_action()))
            elif action == "clearqueue":
                self.events.put(("ok", sc.clear_queue(self.session)))
            elif action == "quit":
                self.events.put(("disarm", None))   # "stop listening": close the window
            elif action in ("next", "prev", "replay"):
                self.playback(action)          # same path as the buttons
            elif action == "help":
                self.events.put(("help", None))
            else:
                result = sc._do(action, self.session)
                self._record_do_undo(action, snap, result)
                self.events.put(("ok", result))
        except (sc.SpotifyError, sc.PlanError) as exc:
            offline = isinstance(exc, sc.SpotifyError) and self.is_offline_error(exc)
            self.events.put(("err", OFFLINE_NOTE if offline else str(exc)))

    # -------------------------------------------------------------- history
    def remember(self, phrase: str) -> None:
        """Record a command (spoken or typed) in the merged list.

        A spoken command arrives twice - once as the row the mic heard, once as
        the command itself - so the raw "heard" row is replaced, not repeated.
        """
        phrase = " ".join(str(phrase).split())
        if not phrase:
            self.hist_pos = len(self.history)
            return
        repeat = bool(self.history and self.history[-1] == phrase)

        # The heard row was written sentence-cased ("  Next") while the phrase
        # here is as recognised ("next"): compare them case- and space-blind,
        # otherwise every lower-case voice command left both rows on screen.
        def same(text: str) -> str:
            return " ".join(str(text).split()).casefold()
        if self.feed and self.feed[-1][1] == "heard" and \
                same(self.feed[-1][0]) == same(sentence_case(phrase)):
            self.feed.pop()
            self._feed_last = 0.0          # the same command again still counts
        if not repeat:
            self.history.append(phrase)
            del self.history[:-50]             # keep this session's last 50
        self.hist_pos = len(self.history)
        shown = phrase if len(phrase) <= 60 else phrase[:59] + "\u2026"
        self._feed_add("\u203a " + shown, "cmd")
        self.log.see("end")                # a new command jumps to the newest row
        self._schedule_log_fade()

    def _show_entry(self) -> None:
        self.entry.delete(0, "end")
        if self.hist_pos < len(self.history):
            self.entry.insert(0, self.history[self.hist_pos])

    def history_back(self, event=None) -> str:
        """Up: recall the previous command and walk the log back with it."""
        self._log_scroll(-1)
        if self.history:
            self.hist_pos = max(0, self.hist_pos - 1)
            self._show_entry()
        return "break"

    def history_forward(self, event=None) -> str:
        """Down: recall the next command and walk the log forward again."""
        self._log_scroll(1)
        if self.history:
            self.hist_pos = min(len(self.history), self.hist_pos + 1)
            self._show_entry()
        return "break"

    def submit_typed(self, event=None) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        log_focus(f"submit {text!r} (foreground={foreground_is(self.root)})")
        self.hist_pos = len(self.history)
        self.entry.delete(0, "end")
        self.log.see("end")                # typing a command returns to the newest row
        self._schedule_log_fade()
        threading.Thread(target=self.handle, args=(text,), kwargs={"explicit": True},
                         daemon=True).start()

    # ----------------------------------------------------------- appearance
    def open_editor(self, tab: "str | None" = None) -> None:
        """Appearance editor: Theme, Background, Player, General and Access tabs."""
        if tab in EDITOR_TAB_KEYS:
            self._editor_tab = tab
        if self.editor is not None and self.editor.winfo_exists():
            if self._editor_pending is not None:
                self._editor_body(self.editor)
                self._place_editor(self.editor)
            self.editor.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Appearance")
        win.configure(bg=BG)
        self.editor = win
        if self._editor_tab not in EDITOR_TAB_KEYS:
            self._editor_tab = "theme"
        self._editor_pending = copy.deepcopy(self.theme)
        self._editor_warning = ""
        self._editor_ui = None             # a new window starts with no cached tabs
        self._preview_live = False
        self._editor_body(win)
        self._place_editor(win)           # panel_place strips the frame
        win.protocol("WM_DELETE_WINDOW", self.close_editor)
        win.bind("<Escape>", lambda _e: self.close_editor())

    def close_editor(self) -> None:
        """Close the editor; anything not Applied is discarded (live preview too)."""
        if self._preview_after:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:  # noqa: BLE001 - already fired
                pass
            self._preview_after = None
        if self.editor is not None and self.editor.winfo_exists():
            self.editor.destroy()
        self.editor = None
        self._editor_pending = None
        self._editor_warning = ""
        self._editor_ui = None
        if getattr(self, "_preview_live", False):
            # Preview painted the window without saving: put the saved theme back
            self._preview_live = False
            self.theme = load_appearance()
            self.rebuild()

    def _place_editor(self, win: tk.Toplevel) -> None:
        """Hug the curator's right edge, top-aligned with it, sized to its content.

        Top-aligned rather than centred: every tab is a different height and
        centring made the panel jump up and down on each tab click, so it never
        stayed in line with the curator. With the top edge pinned to the
        curator's top edge it lines up whichever tab is showing.
        """
        win.update_idletasks()
        # sized to the content itself: a fixed floor used to clip the last row
        panel_place(win, win.winfo_reqwidth(), win.winfo_reqheight(), "right",
                    anchor=self.root, align="top")

    def _editor_switch(self, key: str, win: tk.Toplevel) -> None:
        """Tab click: unsaved edits stay in self._editor_pending while redrawing."""
        if key not in EDITOR_TAB_KEYS:
            return
        self._editor_tab = key
        self._editor_body(win)
        self._place_editor(win)

    def _editor_body(self, win: tk.Toplevel) -> None:
        """(Re)draw the Appearance editor chrome and the active tab from pending.

        Five tabs: Theme (presets + colour swatches), Background (style, glow
        colours, glass/effects sliders, custom picture), Player (window size,
        position, topmost, vinyl deck), General (clock/date callout, frame rate,
        version) and Access (text scale, high contrast, motion, buttons, log
        rows). Every edit goes into self._editor_pending so switching tabs never
        loses work; Apply saves and redraws the whole app, Close discards.

        The chrome (header, tab bar, preview toggle, footer, status line) is
        built ONCE per window and only restyled in place afterwards; each tab's
        content is built once into a frame cached in self._editor_ui["frames"].
        A tab click therefore just recolours the tab buttons and swaps which
        frame is packed. Rebuilding every widget and re-stripping the window
        frame on each click was the 150-370 ms lag between tabs. The shell and
        the cached frames are rebuilt when the pending copy is reloaded (Apply)
        or the theme's colours/fonts change (preview, reset).
        """
        win.configure(bg=BG)
        flash = self._editor_flash
        self._editor_flash = False
        warning = getattr(self, "_editor_warning", "")
        self._editor_warning = ""
        pending = self._editor_pending
        reloaded = pending is None
        if pending is None:
            pending = copy.deepcopy(self.theme)
            self._editor_pending = pending
        active = self._editor_tab if self._editor_tab in EDITOR_TAB_KEYS else "theme"
        self._editor_tab = active
        hint = "Unsaved changes stay while you switch tabs \u00b7 Apply saves \u00b7 Close discards"
        note_text, note_colour = ("applied \u2713 saved", OK) if flash else (hint, MUTED)
        if warning:
            note_text, note_colour = warning, WARN

        sig = self._editor_sig()
        ui = getattr(self, "_editor_ui", None)
        fresh = (ui is None or ui.get("win") is not win or not win.winfo_exists()
                 or ui.get("sig") != sig)
        if not fresh and reloaded:             # pending came fresh from the saved theme
            self._editor_drop_frames(ui)
        if fresh:
            if ui is not None and ui.get("win") is win and win.winfo_exists():
                for child in win.winfo_children():
                    child.destroy()
            ui = {"win": win, "sig": sig, "frames": {}, "shown": None, "tab_btns": {}}
            self._editor_ui = ui
            self._editor_chrome(win, ui, active, note_text, note_colour, flash, warning, hint)
        else:
            # the shell exists: restyle the tab buttons + status line in place
            for key, btn in ui["tab_btns"].items():
                selected = key == active
                face = ACCENT if selected else button_face()
                btn.configure(bg=face, fg=readable_on(face) if selected else MUTED,
                              activebackground=face, activeforeground=FG)
                tipref = getattr(btn, "_tooltip", None)
                if tipref is not None:
                    tipref.text = (f"{dict(EDITOR_TABS).get(key, key)} settings"
                                   + (" (shown now)" if selected else ""))
            ui["note"].configure(text=note_text, fg=note_colour)
            if flash or warning:
                ui["note"].after(3200, lambda w=ui["note"]: w.winfo_exists()
                                 and w.configure(fg=MUTED, text=hint))

        # ---- active tab: a cached frame built once, kept mapped, raised to the top.
        # Never unmapping it is the trick: pack/unpack remapped ~40 widgets per
        # click (measured 16-25 ms just to swap two frames), while tkraise on
        # frames that stay mapped is ~0.4 ms. And the host grows to the largest
        # tab shown so far instead of shrinking per tab: resizing the window on
        # every click repainted it end to end (40-90 ms on screen) AND moved the
        # Apply/Preview buttons up and down under the cursor. Now a click between
        # already-seen tabs only swaps which frame is on top - no relayout.
        host = ui["host"]
        body = ui["frames"].get(active)
        if body is None or not body.winfo_exists():
            body = tk.Frame(host, bg=BG)
            ui["frames"][active] = body
            self._editor_fill_tab(win, body, active, pending)
            # fill the host (not its natural size): the frames underneath stay
            # mapped, so a smaller tab raised over a bigger one must cover it
            # completely or the bigger tab's widgets show around the edges
            body.place(x=0, y=0, relwidth=1.0, relheight=1.0)
            body.update_idletasks()        # so its requested size is current
        body.tkraise()
        ui["need_w"] = max(ui.get("need_w", 0), body.winfo_reqwidth())
        ui["need_h"] = max(ui.get("need_h", 0), body.winfo_reqheight())
        if (int(host.cget("width")), int(host.cget("height"))) != (ui["need_w"], ui["need_h"]):
            host.configure(width=ui["need_w"], height=ui["need_h"])
        ui["shown"] = active

    def _editor_chrome(self, win: tk.Toplevel, ui: dict, active: str, note_text: str,
                       note_colour: str, flash: bool, warning: bool, hint: str) -> None:
        """Build the persistent editor shell once: header, tab bar, preview toggle,
        footer buttons and status line. _editor_body restyles these in place
        afterwards, so the footer callbacks read self._editor_* live, not a
        captured pending copy."""
        def tip(widget, text: str) -> None:
            if EXTENDED_TOOLTIPS and text:
                Tooltip(widget, text)

        # ---- borderless header: drag handle + close chip
        head = tk.Frame(win, bg=HEADER_BG)
        head.pack(fill="x")
        caption = tk.Label(head, text="Appearance", bg=HEADER_BG, fg=FG, font=fs(11, "bold"))
        caption.pack(side="left", padx=(12, 0), pady=6)
        chip_button(head, "\u2715", fg=ERR, hot_fg="#ff9fb0", command=self.close_editor,
                    pack_padx=10)
        attach_drag(win, head, caption)

        # ---- tab bar
        tabs = tk.Frame(win, bg=HEADER_BG)
        tabs.pack(fill="x", padx=12, pady=(0, 5))
        ui["tabs"] = tabs
        for key, label in EDITOR_TABS:
            selected = key == active
            face = ACCENT if selected else button_face()
            btn = tk.Button(tabs, text=label, bg=face,
                            fg=readable_on(face) if selected else MUTED,
                            activebackground=face, activeforeground=FG, relief="flat",
                            bd=0, highlightthickness=0, font=fs(8), padx=8, pady=3,
                            cursor="hand2",
                            command=lambda k=key: self._editor_switch(k, win))
            btn.pack(side="left", padx=(0, 4))
            tip(btn, f"{label} settings" + (" (shown now)" if selected else ""))
            ui["tab_btns"][key] = btn

        # ---- tab host: every visited tab frame lives here, mapped, stacked at 0,0;
        # the active one is raised and the host is sized to it (see _editor_body)
        host = tk.Frame(win, bg=BG)
        host.pack(fill="both", expand=True)
        host.pack_propagate(False)
        ui["host"] = host

        # ---- live preview toggle, then the footer buttons and the status line
        prev_row = tk.Frame(win, bg=HEADER_BG)
        prev_row.pack(fill="x", padx=12, pady=(6, 0))
        preview_var = tk.BooleanVar(value=bool(getattr(self, "_editor_preview", False)))

        def preview_toggled() -> None:
            self._set_editor_preview(bool(preview_var.get()))

        prev_box = tk.Checkbutton(prev_row, text="Preview changes live", variable=preview_var,
                                  bg=HEADER_BG, fg=FG, selectcolor=PANEL2,
                                  activebackground=HEADER_BG, activeforeground=FG,
                                  highlightthickness=0, bd=0, font=fs(8),
                                  command=preview_toggled)
        prev_box.pack(side="left")
        tip(prev_box, "While ticked, every change on any tab is shown in the Curator "
                      "window straight away, without saving. Apply still saves; unticking "
                      "or Close puts the saved theme back.")

        def apply() -> None:
            pending_now = self._editor_pending
            typed = str(pending_now.get("window") or "").strip() or DEFAULTS["window"]
            window, clamped = fit_geometry(typed)
            pending_now["window"] = window
            self._editor_warning = (f"'{typed}' isn't usable - using {window} "
                                    f"(minimum {MIN_W}x{MIN_H})") if clamped else ""
            self._editor_flash = True
            self.apply_theme(pending_now)      # editor stays open and redraws

        def reset_tab() -> None:
            tab_key = self._editor_tab if self._editor_tab in EDITOR_TAB_KEYS else "theme"
            pending_now = self._editor_pending
            for key in EDITOR_TAB_KEYS.get(tab_key, ()):
                pending_now[key] = copy.deepcopy(DEFAULTS[key])
            if tab_key == "access" and str(pending_now.get("preset")) == "mono":
                restore = self._hc_restore
                if restore not in PRESETS or restore == "mono":
                    restore = "nebula"
                preset_backdrop(pending_now, restore)
            self._editor_warning = (f"{dict(EDITOR_TABS).get(tab_key, 'Theme')} tab reset "
                                    "to defaults - press Apply to save")
            self._editor_refresh(win, all_tabs=tab_key == "access")
            self._editor_preview_soon()

        def reset_all() -> None:
            self._editor_pending = copy.deepcopy(DEFAULTS)
            self._editor_warning = "every tab reset to defaults - press Apply to save"
            self._editor_refresh(win, all_tabs=True)
            self._editor_preview_soon()

        bar = tk.Frame(win, bg=HEADER_BG)
        bar.pack(fill="x", pady=(4, 0))
        apply_btn = flat_button(bar, "Apply", command=apply, width=7, padx=(12, 0))
        tip(apply_btn, "Save these Appearance settings and redraw Curator with them. "
                       "The panel stays open so you can keep testing.")
        reset_tab_btn = flat_button(bar, "Reset tab", command=reset_tab, width=8, padx=3)
        tip(reset_tab_btn, "Put every option on the current tab back to its default "
                           "(nothing is saved until you press Apply).")
        reset_all_btn = flat_button(bar, "Reset all", command=reset_all, width=8, padx=3)
        tip(reset_all_btn, "Put every option on all five tabs back to its default "
                           "(nothing is saved until you press Apply).")
        close_btn = flat_button(bar, "Close", command=self.close_editor, width=7, padx=3)
        tip(close_btn, "Close without saving anything changed since the last Apply.")

        note = tk.Label(win, bg=HEADER_BG, fg=note_colour, font=fs(7), text=note_text,
                        anchor="w", justify="left", wraplength=436)
        note.pack(fill="x", padx=12, pady=(3, 6))
        if flash or warning:
            note.after(3200, lambda w=note: w.winfo_exists()
                       and w.configure(fg=MUTED, text=hint))
        ui["note"] = note


    def _editor_fill_tab(self, win: tk.Toplevel, body: tk.Frame, active: str,
                         pending: dict) -> None:
        """Build one Appearance tab's widgets into `body` from the pending copy.

        Called once per tab per cache lifetime (see _editor_body). Every change
        writes into `pending`; chips and preset toggles redraw the tab from it,
        and every edit also asks for a live preview when Preview is ticked.
        """
        from tkinter import colorchooser, filedialog

        def tip(widget, text: str) -> None:
            if EXTENDED_TOOLTIPS and text:
                Tooltip(widget, text)

        def rerender() -> None:
            self._editor_refresh(win)
            self._editor_preview_soon()

        def hint_label(text: str) -> None:
            tk.Label(body, text=text, bg=BG, fg=blend(MUTED, BG, 0.72), anchor="w",
                     justify="left", wraplength=430, font=fs(7)).pack(
                fill="x", padx=14, pady=(1, 2))

        def heading(text: str, first: bool = False) -> None:
            tk.Label(body, text=text, bg=BG, fg=ACCENT, anchor="w",
                     font=fs(8, "bold")).pack(fill="x", padx=14, pady=(5 if first else 8, 2))

        def chips(label: str, options: list, key: "str | None", tip_text: str,
                  on_choose=None) -> None:
            """Labelled chip row: clicking chooses a value (or calls on_choose)."""
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=2)
            name = tk.Label(line, text=label, bg=BG, fg=MUTED, width=15, anchor="w",
                            font=fs(8))
            name.pack(side="left")
            tip(name, tip_text)
            row = tk.Frame(line, bg=BG)
            row.pack(side="left")

            def choose(value) -> None:
                if on_choose is not None:
                    on_choose(value)
                else:
                    pending[key] = value
                rerender()

            for value, text in options:
                chosen = key is not None and pending.get(key) == value
                face = ACCENT if chosen else button_face()
                btn = tk.Button(row, text=text, bg=face,
                                fg=readable_on(face) if chosen else FG,
                                activebackground=face, activeforeground=FG, relief="flat",
                                bd=0, highlightthickness=0, font=fs(8), padx=6, pady=2,
                                cursor="hand2", command=lambda v=value: choose(v))
                btn.pack(side="left", padx=(0, 3))
                tip(btn, tip_text)

        def sliders(entries: list) -> None:
            """Two-column grid of sliders: (key, label, low, high, tooltip, suffix)."""
            grid = tk.Frame(body, bg=BG)
            grid.pack(fill="x", padx=6, pady=2)
            grid.columnconfigure(0, weight=1, uniform="slider")
            grid.columnconfigure(1, weight=1, uniform="slider")
            for index, (key, label, low, high, tip_text, suffix) in enumerate(entries):
                cell = tk.Frame(grid, bg=BG)
                cell.grid(row=index // 2, column=index % 2, sticky="ew",
                          padx=(8, 4), pady=1)
                try:
                    value = int(float(pending.get(key, DEFAULTS[key])))
                except (TypeError, ValueError):
                    value = int(DEFAULTS[key])
                name = tk.Label(cell, text=label, bg=BG, fg=MUTED, width=14, anchor="w",
                                font=fs(8))
                name.pack(side="left")
                tip(name, tip_text)
                shown = tk.Label(cell, text=f"{value}{suffix}", bg=BG, fg=FG, width=4,
                                 anchor="e", font=fs(8))
                shown.pack(side="right")
                var = tk.IntVar(value=value)

                def changed(_raw=None, k=key, lo=low, hi=high, v=var, lab=shown, suf=suffix):
                    try:
                        number = max(int(lo), min(int(hi), int(v.get())))
                    except (tk.TclError, ValueError):
                        return
                    pending[k] = number
                    if lab.winfo_exists():
                        lab.configure(text=f"{number}{suf}")
                    self._editor_preview_soon()

                scale = tk.Scale(cell, from_=low, to=high, orient="horizontal",
                                 variable=var, showvalue=0, length=74, bg=BG, fg=FG,
                                 troughcolor=PANEL2, highlightthickness=0, bd=0,
                                 sliderrelief="flat", sliderlength=12, width=7,
                                 activebackground=ACCENT, command=changed)
                scale.pack(side="left", fill="x", expand=True, padx=2)
                tip(scale, tip_text)

        def toggle(key: str, label: str, tip_text: str, text: str = "on",
                   command=None) -> tk.BooleanVar:
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=1)
            name = tk.Label(line, text=label, bg=BG, fg=MUTED, width=15, anchor="w",
                            font=fs(8))
            name.pack(side="left")
            tip(name, tip_text)
            var = tk.BooleanVar(value=bool(pending.get(key)))

            def changed() -> None:
                pending[key] = bool(var.get())
                if command is not None:
                    command()
                self._editor_preview_soon()

            box = tk.Checkbutton(line, text=text, variable=var, bg=BG, fg=FG,
                                 selectcolor=PANEL2, activebackground=BG,
                                 activeforeground=FG, highlightthickness=0, bd=0,
                                 font=fs(8), command=changed)
            box.pack(side="left")
            tip(box, tip_text)
            return var

        def dropdown(key: str, label: str, options: list, tip_text: str,
                     on_change=None) -> tk.StringVar:
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=2)
            name = tk.Label(line, text=label, bg=BG, fg=MUTED, width=15, anchor="w",
                            font=fs(8))
            name.pack(side="left")
            tip(name, tip_text)
            display = {lab: val for val, lab in options}
            current = pending.get(key)
            current_label = next((lab for val, lab in options if val == current),
                                 options[0][1])
            var = tk.StringVar(value=current_label)

            def changed(*_args) -> None:
                value = display.get(var.get(), current)
                if pending.get(key) != value:
                    pending[key] = value
                    if on_change is not None:
                        on_change()
                    self._editor_preview_soon()

            var.trace_add("write", changed)
            menu = tk.OptionMenu(line, var, *[lab for _val, lab in options])
            menu.configure(bg=PANEL2, fg=FG, activebackground=PANEL2, activeforeground=FG,
                           highlightthickness=0, bd=0, width=20, anchor="w", font=fs(8))
            menu["menu"].configure(bg=PANEL2, fg=FG, activebackground=ACCENT,
                                   activeforeground=BG, font=fs(8))
            menu.pack(side="left")
            tip(menu, tip_text)
            return var

        # ------------------------------------------------------------ Theme
        if active == "theme":
            heading("PRESETS", first=True)
            grid = tk.Frame(body, bg=BG)
            grid.pack(fill="x", padx=14, pady=2)
            for index, key in enumerate(PRESET_ORDER):
                chosen = str(pending.get("preset")) == key
                face = ACCENT if chosen else button_face()
                btn = tk.Button(grid, text=PRESETS[key]["name"], bg=face,
                                fg=readable_on(face) if chosen else FG,
                                activebackground=face, activeforeground=FG, relief="flat",
                                bd=0, highlightthickness=0, font=fs(8), padx=6, pady=3,
                                cursor="hand2",
                                command=lambda k=key: (preset_backdrop(pending, k), rerender()))
                btn.grid(row=index // 3, column=index % 3, sticky="ew", padx=2, pady=2)
                tip(btn, f"{PRESETS[key]['name']}: loads this preset's palette and "
                         "background style. Fine colour edits below are replaced.")
            for col in range(3):
                grid.columnconfigure(col, weight=1, uniform="preset")

            heading("COLOURS (fine-tune)")
            palette = tk.Frame(body, bg=BG)
            palette.pack(fill="x", padx=14, pady=2)
            swatch_keys = [k for k in PALETTE_KEYS if k != "backdrop_accents"]
            swatches: dict = {}

            def pick_colour(key: str) -> None:
                current = str(pending.get(key) or DEFAULTS.get(key) or "#000000")
                chosen = colorchooser.askcolor(color=current, parent=win)[1]
                if not chosen:
                    return
                chosen = chosen.lower()
                pending[key] = chosen
                swatch = swatches.get(key)
                if swatch is not None and swatch.winfo_exists():
                    swatch.configure(bg=chosen, fg=readable_on(chosen),
                                     text=f"{COLOUR_LABELS.get(key, key)} {chosen}",
                                     activebackground=chosen,
                                     activeforeground=readable_on(chosen))
                self._editor_preview_soon()

            for index, key in enumerate(swatch_keys):
                value = str(pending.get(key, DEFAULTS[key]))
                cell = tk.Frame(palette, bg=button_edge())
                cell.grid(row=index // 4, column=index % 4, padx=2, pady=2, sticky="ew")
                button = tk.Button(cell, text=f"{COLOUR_LABELS.get(key, key)} {value}",
                                   bg=value,
                                   fg=readable_on(value), width=13, relief="flat", bd=0,
                                   highlightthickness=0, activebackground=value,
                                   activeforeground=readable_on(value), font=fs(7),
                                   cursor="hand2", command=lambda k=key: pick_colour(k))
                button.pack(fill="x", padx=1, pady=1)
                tip(button, f"{COLOUR_LABELS.get(key, key)}: {value}. Click to pick a new colour - fine-tunes "
                            "the preset without changing its name.")
                swatches[key] = button
            for col in range(4):
                palette.columnconfigure(col, weight=1, uniform="swatch")
            hint_label("Colour changes preview after Apply. The three background glow "
                       "colours live under Background \u203a preset glows.")

        # ------------------------------------------------------- Background
        elif active == "background":
            heading("BACKGROUND STYLE", first=True)
            chips("Style", [("silk", "Silk"), ("aurora", "Aurora"), ("bloom", "Bloom"),
                            ("waves", "Waves"), ("nebula", "Nebula"),
                            ("gradient", "Gradient")], "bg_style",
                  "The backdrop art style drawn behind the glass panels.")
            chips("Glow Colours", [("album", "Album art"), ("preset", "Preset"),
                                   ("custom", "Custom hue")], "palette_source",
                  "Where the three glow colours come from: pulled from the current "
                  "album cover, the preset's own accents, or a hue you pick.")
            sliders([("custom_hue", "Custom Hue", 0, 360,
                      "Hue used when glow colours = Custom hue (0 red, 120 green, "
                      "240 blue, 265 violet).", "\u00b0")])
            chips("Preset Glows", [(k, PRESETS[k]["name"]) for k in PRESET_ORDER], None,
                  "Load a preset's glow colours (and background style).",
                  on_choose=lambda k: preset_backdrop(pending, k))
            hint_label("Mono Contrast always keeps a flat black background.")
            heading("GLASS & EFFECTS")
            sliders([
                ("glass_opacity", "Glass Opacity", 20, 100,
                 "How solid the panels look: 100 = solid, lower lets more of the "
                 "backdrop tint show through.", "%"),
                ("backdrop_dim", "Backdrop Dim", 0, 85,
                 "Darkens the backdrop behind the panels so text stays readable.", "%"),
                ("backdrop_blur", "Blur", 0, 40, "Softens the backdrop art.", " px"),
                ("grain", "Grain", 0, 30, "Subtle film grain over the backdrop.", "%"),
                ("brightness", "Brightness", 40, 160, "Backdrop brightness.", "%"),
                ("saturation", "Saturation", 0, 200,
                 "Backdrop colour strength: 0 grey, 200 vivid.", "%"),
                ("contrast", "Contrast", 40, 160, "Backdrop contrast.", "%"),
                ("vignette", "Vignette", 0, 100,
                 "Darkens the corners of the backdrop.", "%"),
                ("pattern_size", "Pattern Size", 40, 200,
                 "Scale of the style's ribbons, waves or star field.", "%"),
                ("particles", "Particles", 0, 100,
                 "Amount/brightness of the stars in the Nebula style.", "%"),
            ])
            heading("MOTION")
            dropdown("pattern_direction", "Pattern Direction",
                     [("normal", "Normal"), ("reverse", "Reverse")],
                     "Which way animated ribbons and waves drift in the motion frames.")
            dropdown("motion", "Motion", [(m, m.capitalize()) for m in MOTION_MODES],
                     "Background drift while music plays and Curator is focused: Off, "
                     "Subtle or Full (a few pre-rendered frames, low CPU).")
            heading("CUSTOM BACKGROUND PICTURE")
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=2)
            name = tk.Label(line, text="Picture", bg=BG, fg=MUTED, width=15, anchor="w",
                            font=fs(8))
            name.pack(side="left")
            tip(name, "Optional picture shown instead of the gradient behind the glass. "
                      "Cover-fitted, then dimmed/blurred by the sliders above.")
            bg_var = tk.StringVar(value=str(pending.get("custom_bg") or ""))

            def set_bg(*_args) -> None:
                pending["custom_bg"] = bg_var.get().strip()
                self._editor_preview_soon()

            bg_var.trace_add("write", set_bg)

            def browse() -> None:
                chosen = filedialog.askopenfilename(
                    parent=win, title="Pick a background picture",
                    filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"),
                               ("All files", "*.*")])
                if chosen:
                    bg_var.set(chosen)

            tk.Entry(line, textvariable=bg_var, width=26, bg=PANEL2, fg=FG, bd=0,
                     insertbackground=FG, font=fs(8)).pack(side="left", padx=(0, 4))
            browse_btn = flat_button(line, "Browse", command=browse, width=6, padx=2)
            tip(browse_btn, "Pick an image file for the backdrop.")
            clear_btn = flat_button(line, "Clear", command=lambda: bg_var.set(""),
                                    width=5, padx=2)
            tip(clear_btn, "Remove the custom picture and go back to the gradient.")

        # ---------------------------------------------------------- Player
        elif active == "player":
            heading("WINDOW", first=True)
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=2)
            name = tk.Label(line, text="Window Size", bg=BG, fg=MUTED, width=15, anchor="w",
                            font=fs(8))
            name.pack(side="left")
            tip(name, f"Window size as WIDTHxHEIGHT pixels, e.g. 600x360. Minimum "
                      f"{MIN_W}x{MIN_H}; the window is clamped to fit the monitor.")
            win_var = tk.StringVar(value=str(pending.get("window") or DEFAULTS["window"]))

            def set_window(*_args) -> None:
                pending["window"] = win_var.get().strip()
                # only a complete WxH previews: half-typed sizes would clamp to the
                # minimum and snap the window around while typing
                parts = pending["window"].lower().split("x")
                if len(parts) == 2 and all(part.isdigit() for part in parts):
                    self._editor_preview_soon()

            win_var.trace_add("write", set_window)
            tk.Entry(line, textvariable=win_var, width=10, bg=PANEL2, fg=FG, bd=0,
                     insertbackground=FG, font=fs(8)).pack(side="left", padx=(0, 6))
            std_btn = flat_button(line, "Standard", command=lambda: win_var.set("600x360"),
                                  width=8, padx=2)
            tip(std_btn, "Standard size: 600 x 360 (the default).")
            cmp_btn = flat_button(line, "Compact", command=lambda: win_var.set("500x284"),
                                  width=8, padx=2)
            tip(cmp_btn, "Compact size: 500 x 284.")
            heading("BEHAVIOUR")
            dropdown("position", "Position",
                     [(p, ("Last spot" if p == "last" else p.replace("-", " ").title()))
                      for p in POSITIONS],
                     "Where the window opens on the primary monitor: centre, a corner, "
                     "or the last spot you dragged it to. Used on Apply and at launch.")
            toggle("always_on_top", "Always on Top",
                   "Keep Curator above other windows.", "on")
            toggle("vinyl", "Vinyl Deck",
                   "Show a static vinyl record beside the album cover. Purely visual.",
                   "on")
            hint_label("Window size and position apply when you press Apply. "
                       "'Last spot' remembers where the window was dragged.")

        # --------------------------------------------------------- General
        elif active == "general":
            heading("CLOCK CALLOUT", first=True)
            toggle("show_clock", "Show Clock",
                   "Show the local time in the header's top-left corner, e.g. 6:10 PM.",
                   "on")
            toggle("show_date", "Show Date",
                   "Show the date under the time, e.g. 12/29/26.", "on")
            dropdown("clock_size", "Clock Size",
                     [(s, s.capitalize()) for s in CLOCK_SIZES],
                     "Text size of the clock and date callout: small, medium or large.")
            hint_label("The clock follows the Windows clock and time zone - 12-hour with "
                       "no leading zero (6:10 PM) and the date as M/D/YY (12/29/26). "
                       "It ticks every second.")
            heading("MOTION FRAME RATE")
            dropdown("motion_fps", "Frame Rate",
                     [(10, "10 fps"), (15, "15 fps"), (30, "30 fps")],
                     "How many backdrop frames per second play while Motion is running "
                     "(turn Motion on under Background).")
            heading("ABOUT")
            hint_label(f"Curator v{sc.app_version()}  \u00b7  Appearance is saved to "
                       "curator/appearance.json")
            # Attribution: Spotify supplies the metadata, artwork and playback state.
            # The official white icon (Spotify's developer brand assets, unmodified,
            # resized proportionally) sits beside the credit and a link to Spotify.
            attrib = tk.Frame(body, bg=BG)
            attrib.pack(fill="x", padx=14, pady=(4, 2))
            self._spotify_badge = None
            try:
                from PIL import Image, ImageTk
                badge = Image.open(sc.HERE / "branding" / "spotify-icon-white.png")
                badge = badge.convert("RGBA").resize((22, 22), Image.LANCZOS)
                self._spotify_badge = ImageTk.PhotoImage(badge, master=self.root)
                tk.Label(attrib, image=self._spotify_badge, bg=BG, bd=0).pack(side="left")
            except Exception:  # noqa: BLE001 - the text attribution still shows
                self._spotify_badge = None
            cred = tk.Frame(attrib, bg=BG)
            cred.pack(side="left", padx=(12, 0))       # >= the logo's exclusion zone
            tk.Label(cred, text="Metadata, artwork and playback state are supplied by "
                                "Spotify.", bg=BG, fg=blend(MUTED, BG, 0.72), anchor="w",
                     justify="left", wraplength=390, font=fs(7)).pack(anchor="w")
            open_link = tk.Label(cred, text="OPEN SPOTIFY", bg=BG, fg=ACCENT,
                                 cursor="hand2", font=fs(7, "underline"))
            open_link.pack(anchor="w")
            open_link.bind("<Button-1>",
                           lambda _e: webbrowser.open(sc.SPOTIFY_WEB))
            tip(open_link, "Opens open.spotify.com in your browser - the service that "
                           "supplies the music shown in Curator.")

        # ---------------------------------------------------------- Access
        elif active == "access":
            heading("TEXT & CONTRAST", first=True)
            chips("Text Scale", [(s, f"{s}%") for s in TEXT_SCALES], "text_scale",
                  "Scales every font in the Curator window and panels: 100% is normal, "
                  "150% is the largest. Takes effect on Apply.")
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=1)
            name = tk.Label(line, text="High Contrast", bg=BG, fg=MUTED, width=15,
                            anchor="w", font=fs(8))
            name.pack(side="left")
            hc_tip = ("Switches to the Mono Contrast preset: flat black background, "
                      "pure white text, bright borders. Unticking restores the preset "
                      "you had before.")
            tip(name, hc_tip)
            hc_var = tk.BooleanVar(value=str(pending.get("preset")) == "mono")

            def hc_changed() -> None:
                if hc_var.get():
                    if str(pending.get("preset")) != "mono":
                        self._hc_restore = str(pending.get("preset") or "nebula")
                    preset_backdrop(pending, "mono")
                else:
                    restore = self._hc_restore
                    if restore not in PRESETS or restore == "mono":
                        restore = "nebula"
                    preset_backdrop(pending, restore)
                # the preset changes the Theme tab too: drop every cached tab frame
                self._editor_refresh(win, all_tabs=True)
                self._editor_preview_soon()

            hc_box = tk.Checkbutton(line, text="on (Mono Contrast)", variable=hc_var, bg=BG,
                                    fg=FG, selectcolor=PANEL2, activebackground=BG,
                                    activeforeground=FG, highlightthickness=0, bd=0,
                                    font=fs(8), command=hc_changed)
            hc_box.pack(side="left")
            tip(hc_box, hc_tip)
            toggle("reduced_motion", "Reduced Motion",
                   "Stop all background drift, even while music plays and the window "
                   "is focused.", "on")
            toggle("larger_buttons", "Larger Buttons",
                   "Bigger toolbar, transport and header buttons with a larger label "
                   "font. With it on the toolbar needs a window at least 540 px wide.",
                   "on")
            toggle("strong_focus", "Strong Focus Ring",
                   "Brighter outline around the card, log and input box so the focused "
                   "panel is easy to see.", "on")
            toggle("cb_safe", "Colour-Blind Safe",
                   "Use colour-blind-safe colours for OK, error and warning feedback "
                   "instead of green, red and amber.", "on")
            toggle("extended_tooltips", "Extended Tooltips",
                   "Hover explanations on the toolbar, transport buttons and every "
                   "setting name in this editor.", "on")
            heading("ACTIVITY LOG")
            chips("Log Rows", [(n, f"{n} rows") for n in LOG_ROW_CHOICES], "log_rows",
                  "How many rows the compact log shows (5, 10 or 99). The Log button "
                  "always expands up to 99 entries.")
            heading("SHORTCUTS")
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=14, pady=2)
            kbd_btn = flat_button(line, "Keyboard shortcuts\u2026",
                                  command=self.open_shortcuts, width=20, padx=2)
            tip(kbd_btn, "Open a quick reference of every key and shortcut.")

    def _editor_sig(self) -> tuple:
        """Colours/fonts the editor's own widgets use: a change means a fresh shell + cache.

        PANEL, LOG_BG and ENTRY_BG are left out on purpose: the editor never
        paints with them, so a preview that only moves Glass Opacity or the log
        colour must not throw its widgets away mid-drag.
        """
        return (BG, PANEL2, HEADER_BG, FG, MUTED, ACCENT, ACCENT2, OK, ERR, WARN,
                round(float(TEXT_SCALE)), bool(LARGER_BUTTONS), bool(EXTENDED_TOOLTIPS))

    @staticmethod
    def _editor_drop_frames(ui: dict) -> None:
        """Throw away the cached tab frames (they were drawn from an older pending)."""
        for frame in ui.get("frames", {}).values():
            try:
                if frame.winfo_exists():
                    frame.destroy()
            except tk.TclError:
                pass
        ui["frames"] = {}
        ui["shown"] = None

    def _editor_refresh(self, win: tk.Toplevel, all_tabs: bool = False) -> None:
        """Redraw the active tab from the pending copy (only its frame, unless all_tabs)."""
        ui = getattr(self, "_editor_ui", None)
        if ui is not None and ui.get("win") is win and win.winfo_exists():
            if all_tabs:
                self._editor_drop_frames(ui)
            else:
                active = self._editor_tab
                frame = ui["frames"].pop(active, None)
                if frame is not None and frame.winfo_exists():
                    frame.destroy()
                if ui.get("shown") == active:
                    ui["shown"] = None
        self._editor_body(win)
        self._place_editor(win)

    def _editor_preview_soon(self) -> None:
        """Ask for a live preview; quick edits (a slider drag) coalesce into one redraw."""
        if not getattr(self, "_editor_preview", False):
            return
        if self._preview_after:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:  # noqa: BLE001 - already fired
                pass
        self._preview_after = self.root.after(140, self._editor_preview_now)

    def _editor_preview_now(self) -> None:
        """Paint the window with the pending edits - in memory only, nothing is saved."""
        self._preview_after = None
        if not getattr(self, "_editor_preview", False) or self._editor_pending is None:
            return
        editor = self.editor
        if editor is None or not editor.winfo_exists():
            return
        before = window_rect(self.root)
        theme = copy.deepcopy(self._editor_pending)
        # a half-typed window size would otherwise reach place() unvalidated
        theme["window"], _clamped = fit_geometry(str(theme.get("window") or DEFAULTS["window"]))
        apply_theme_globals(theme)         # paints with the pending copy - NOT saved
        self.theme = theme
        self._preview_live = True
        self.rebuild()
        after = window_rect(self.root)
        if after[0] != before[0] or after[1] != before[1]:
            # rebuild() placed the window from the Position setting; a preview must
            # leave it where it is (only Apply moves it). Keep the spot, take the size.
            set_window_rect(self.root, before[0], before[1], after[2], after[3])

    def _set_editor_preview(self, on: bool) -> None:
        """Preview checkbox: ticked shows pending live; unticked puts the saved theme back."""
        self._editor_preview = bool(on)
        if self._editor_preview:
            self._editor_preview_now()
            return
        if self._preview_after:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:  # noqa: BLE001 - already fired
                pass
            self._preview_after = None
        if getattr(self, "_preview_live", False):
            self._preview_live = False
            self.theme = load_appearance()
            self.rebuild()


    def apply_theme(self, data: dict) -> None:
        save_appearance(copy.deepcopy(data))
        self.theme = load_appearance()
        self._editor_pending = None       # the editor redraws from the saved theme
        self._preview_live = False        # saved: nothing left on screen as a preview
        self.rebuild()

    def rebuild(self) -> None:
        """Recreate the window with the current theme, keeping the activity list."""
        editor = self.editor
        if editor is not None and not editor.winfo_exists():
            editor = self.editor = None
        shortcuts = getattr(self, "shortcuts_win", None)
        if shortcuts is not None and shortcuts.winfo_exists():
            shortcuts.destroy()
        self.shortcuts_win = None
        for task in (self._stage_after, self._motion_after, self._clock_after):
            if task:
                try:
                    self.root.after_cancel(task)
                except Exception:  # noqa: BLE001 - already gone
                    pass
        self._stage_after = self._motion_after = self._clock_after = None
        self._motion_key = None
        self._motion_photos = []
        for child in self.root.winfo_children():
            if editor is not None and child is editor:
                continue                          # keep the editor alive
            child.destroy()
        self.commands_win = None                  # restyle drops the old reference
        self.settings_win = None
        self._debug_win = None                    # ...and the Debug window: reopened below
        self._debug_text = None
        self.root.configure(bg=BG)
        try:
            self.root.attributes("-topmost", bool(self.theme.get("always_on_top")))
        except Exception:  # noqa: BLE001 - topmost is cosmetic
            pass
        place(self.root, WINDOW, position=self.theme.get("position", "center"),
              last=(self.theme.get("last_x", -1), self.theme.get("last_y", -1)))
        self._collapsed_rect = None               # the new place() starts compact
        self._build()
        if self._log_expanded:                    # keep the Log button's state on restyle
            self._grow_log()
        if self._debug_on:                        # reopen in the new theme, tail intact
            self._open_debug_window()
        if self.art_source:                       # art size changed: re-render the cover
            threading.Thread(target=self.load_art, args=(self.art_source,), daemon=True).start()
        self.set_status(*self._status_text)       # the merged feed survived the rebuild
        if editor is not None:                    # restyle it in place, keep it on top
            self._editor_body(editor)
            self._place_editor(editor)
            editor.lift()

    def open_shortcuts(self) -> None:
        """Keyboard + mouse quick reference (Access tab > Keyboard shortcuts...)."""
        existing = getattr(self, "shortcuts_win", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Shortcuts")
        win.configure(bg=BG)
        self.shortcuts_win = win
        head = tk.Frame(win, bg=HEADER_BG)
        head.pack(fill="x")
        caption = tk.Label(head, text="Keyboard shortcuts", bg=HEADER_BG, fg=FG,
                           font=fs(11, "bold"))
        caption.pack(side="left", padx=(12, 0), pady=6)
        chip_button(head, "\u2715", fg=ERR, hot_fg="#ff9fb0",
                    command=lambda: self._close_shortcuts(win), pack_padx=10)
        attach_drag(win, head, caption)
        try:
            hold_choice = str(sc.load_config().get("hold_key") or "numpad_enter")
            hold_key = sc.HOLD_KEYS.get(hold_choice, sc.HOLD_KEYS["numpad_enter"])[2]
        except Exception:  # noqa: BLE001 - fall back to the default key name
            hold_key = "Numpad Enter"
        rows = (
            ("Hold " + hold_key,
             "Push-to-talk: hold the key, speak, release to send. Change it in "
             "Setup \u203a hold key."),
            ("Enter", "Send what you typed in the input box."),
            ("Up / Down", "Walk back through this session's commands (and scroll the log)."),
            ("Mouse wheel", "Scroll the activity log, or the Debug window when open."),
            ("Esc", "Close the Appearance editor or the Shortcuts panel."),
            ("Say " + wake_say(" / "),
             "Hands-free: opens the mic for your next request (Mic button armed). "
             "Settings \u203a Activation Phrases changes the phrases."),
            ("Log button", "Expand the log to up to 99 entries; click again to fold back."),
            ("Debug button", "Live debug log on/off - what Curator is doing right now."),
            ("Cmds button", "Every command Curator understands, with examples."),
            ("Theme / Setup", "Appearance editor / microphone, hold key and speech setup."),
            ("Transport", "Previous, play/pause and next buttons (click)."),
            ("Header", "Drag to move the window; \u2013 minimises, \u2715 closes Curator."),
        )
        grid = tk.Frame(win, bg=BG)
        grid.pack(fill="both", expand=True, padx=12, pady=8)
        for row, (key, text) in enumerate(rows):
            left = tk.Label(grid, text=key, bg=BG, fg=ACCENT, anchor="w", justify="left",
                            font=fs(8, "bold"), width=22)
            left.grid(row=row, column=0, sticky="nw", padx=(0, 6), pady=2)
            right = tk.Label(grid, text=text, bg=BG, fg=FG, anchor="w", justify="left",
                             wraplength=330, font=fs(8))
            right.grid(row=row, column=1, sticky="w", pady=2)
        win.update_idletasks()
        panel_place(win, win.winfo_reqwidth(), win.winfo_reqheight(), "left",
                    anchor=self.root)
        win.protocol("WM_DELETE_WINDOW", lambda: self._close_shortcuts(win))
        win.bind("<Escape>", lambda _e: self._close_shortcuts(win))

    def _close_shortcuts(self, win: tk.Toplevel) -> None:
        if win is not None and win.winfo_exists():
            win.destroy()
        if getattr(self, "shortcuts_win", None) is win:
            self.shortcuts_win = None


    # --------------------------------------------------------------- player
    def refresh_now(self, queue: bool = True) -> None:
        """Make the card catch up straight away instead of at the next tick.

        Called after every command: the request round trip is ~0.3 s, so the
        screen shows the result immediately rather than up to a full poll later.

        The queue also gets a *settle window*: Spotify takes a moment to report a
        song that was just queued, so a single immediate fetch can come back with
        the old list and then not be retried for POLL_QUEUE seconds. For the next
        few seconds the queue is re-fetched on every poll, which turns that into
        a sub-second correction.

        Any call (a command, a player button) also opens the fast polling window
        (POLL_FAST_WINDOW) so the card keeps catching up at POLL_PLAYING/POLL_PAUSED
        for the next half minute before settling back to POLL_SLOW.
        """
        self._fast_until = time.monotonic() + POLL_FAST_WINDOW
        if queue:
            self._queue_at = 0.0          # re-fetch the up-next preview now...
            self._queue_dirty = time.monotonic() + QUEUE_SETTLE  # ...and for a bit
        self._poll_now.set()

    def poll_interval(self) -> float:
        """Seconds to the next poll: fast inside a fast window, slow once settled.

        A hidden card (minimised or tray-only) never pays for the fast window -
        nothing is on screen to keep fresh, and refresh_now still wakes the
        poller the instant a command needs it. With the card visible, a paused
        or empty player backs off to POLL_IDLE because nothing on it can move
        until something plays again (and playing is caught by the next poll or
        at once by any command / button / restore).
        """
        if self._cancel_on_play and self._playing and self._total_ms:
            if self._total_ms - self._elapsed_ms() <= CANCEL_WATCH_MS:
                return POLL_PLAYING       # an undo-skip is about to start - catch it fast
        if self._hidden:
            return POLL_HIDDEN_PLAYING if self._playing else POLL_HIDDEN_PAUSED
        if time.monotonic() < self._fast_until:
            return POLL_PLAYING if self._playing else POLL_PAUSED
        if not self._playing:
            return POLL_IDLE
        return POLL_SLOW

    def poll_player(self, once: bool = False) -> None:
        while True:
            started = time.monotonic()
            interval = POLL_SLOW
            fast = False
            try:
                state = self.session.request("GET", "/me/player") or {}
                item = state.get("item") or {}
                self.debug(f"poll ok ({time.monotonic() - started:.2f} s): "
                           f"{(item.get('name') or 'nothing playing')!r} "
                           f"playing={bool(state.get('is_playing'))} "
                           f"{int(state.get('progress_ms') or 0) // 1000}s/"
                           f"{int(item.get('duration_ms') or 0) // 1000}s")
                images = ((item.get("album") or {}).get("images")) or []
                self.events.put(("now", {
                    "title": item.get("name") or "nothing playing",
                    "artists": ", ".join(a.get("name", "") for a in (item.get("artists") or [])),
                    "progress": int(state.get("progress_ms") or 0),
                    "total": int(item.get("duration_ms") or 0),
                    "playing": bool(state.get("is_playing")),
                    "allow_prev": not bool((state.get("actions") or {})
                                           .get("disallows", {}).get("skipping_prev")),
                    "allow_next": not bool((state.get("actions") or {})
                                           .get("disallows", {}).get("skipping_next")),
                    "uri": item.get("uri") or "",
                    "art": best_art(images, self._art_px),
                    # kept so `undo` can put the old value back
                    "volume": (state.get("device") or {}).get("volume_percent"),
                    "repeat": state.get("repeat_state") or "off",
                    "shuffle": bool(state.get("shuffle_state")),
                }))
                # Up next costs one extra call per 10 s (or a track change), not
                # one per poll - /me/player itself does not carry the queue.
                track_id = item.get("id")
                # paused: the queue can only change by an action here, which sets
                # _queue_dirty and opens the fast window - so read it far less often
                every = POLL_QUEUE if self._playing else POLL_QUEUE_PAUSED
                stale = (time.monotonic() - self._queue_at > every
                         or time.monotonic() < self._queue_dirty)
                # Up next is only ever painted on the card: a hidden card skips
                # the read (restoring it calls refresh_now), and with no track
                # playing there is no queue to preview.
                if not item:
                    self._queue_track = None
                elif not self._hidden and (stale or track_id != self._queue_track):
                    self._queue_at = time.monotonic()
                    self._queue_track = track_id
                    queue_state = self.session.request("GET", "/me/player/queue") or {}
                    upcoming = (queue_state.get("queue") or [{}])
                    upcoming = upcoming[0] if upcoming else {}
                    self.debug(f"queue: {len(queue_state.get('queue') or [])} upcoming, "
                               f"next {(upcoming.get('name') or 'queue empty')!r}")
                    self.events.put(("next", {
                        "position": 1,
                        "total": len(queue_state.get("queue") or []),
                        "title": upcoming.get("name") or "",
                        "artists": ", ".join(a.get("name", "")
                                             for a in (upcoming.get("artists") or [])),
                        "art": best_art(((upcoming.get("album") or {}).get("images")) or [], NEXT_ART),
                    }))
                fast = time.monotonic() < self._fast_until
                interval = self.poll_interval()
            except Exception as exc:  # noqa: BLE001 - offline, no device, rate limit
                interval = POLL_BACKOFF
                self.debug(f"poll failed: {type(exc).__name__}: {exc}")
            if once:
                return
            # Wait for the next tick, minus however long the request itself took,
            # and wake early when a command needs the screen to catch up.
            wait = max(0.05, interval - (time.monotonic() - started))
            self.debug(f"next poll in {wait:.2f} s (interval {interval:.1f} s"
                       f"{', fast window' if fast else ''})")
            self._poll_now.wait(wait)
            self._poll_now.clear()

    # ----------------------------------------------------------------- pump
    def pump(self) -> None:
        # Reschedule BEFORE handling anything: if one event raises, the pump used
        # to die with it, which froze every update in the window from then on.
        self._pump_id = self.root.after(PUMP_MS, self.pump)
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "level":
                    if self._wake or self._holding:
                        self._draw_dot(payload)   # the ring only fills while it takes input
                    if self._wake and payload >= self._voice_threshold:
                        # speaking keeps the window open - never cut off mid-request
                        self._listen_until = time.monotonic() + LISTEN_SECONDS
                        if self._debug_on and time.monotonic() - self._debug_level_at >= 1.0:
                            self._debug_level_at = time.monotonic()
                            self.debug(f"mic level {payload} >= wake level "
                                       f"{self._voice_threshold}: window kept open")
                elif kind == "history":
                    self.remember(payload)
                elif kind == "help":
                    if not self.headless:
                        self.open_commands()
                elif kind == "wakeup":
                    self.wake_up(payload is not False)
                elif kind == "listened":
                    if self._wake:               # a request was heard: restart the countdown
                        self._listen_until = time.monotonic() + LISTEN_SECONDS
                        self.debug(f"request heard: hands-free window reset to "
                                   f"{LISTEN_SECONDS:.0f} s")
                elif kind == "disarm":
                    if self._voice_on:
                        self.set_voice(False)        # "stop listening": Mic off
                    else:
                        self.write("mic is not listening", "info")
                elif kind == "now":
                    self.update_now(payload)
                elif kind == "art":
                    self.art_img = payload
                    self.art.configure(image=payload, text="")
                elif kind == "palette":
                    self._set_palette(payload)
                elif kind == "motion_frames":
                    self._handle_motion_frames(payload)
                elif kind == "next":
                    self.update_next(payload)
                elif kind == "next_art":
                    self.next_art_img = payload
                    self.next_art.configure(image=payload, text="")
                elif kind == "heard":
                    self.write(payload, "heard")
                elif kind in ("ok", "err", "info", "warn"):
                    self.write(payload, kind)
                elif kind == "state":
                    self.set_status(*payload)
                elif kind == "off":
                    text, colour = payload
                    self.proc = None
                    self._mic_ready = False
                    self.debug(f"listener off: {text}")
                    self.listening = False          # flip first, so the ring redraws muted
                    self._mic_off = True
                    self._mic_retries += 1
                    self.set_status(text, colour)
                elif kind == "close":
                    self.quit()
                    return
        except queue.Empty:
            pass
        if (self._wake and not self._holding
                and time.monotonic() >= self._listen_until):
            # quiet open (one-breath wake) -> quiet close: no orphan "Loop Closed"
            self.set_wake(False, LOOP_CLOSED_NOTE if self._wake_announced else "")
        self._sync_visibility()          # minimised / restored -> back off / refresh
        if self._debug_on:
            self._debug_drain()          # draw new debug lines on the Tk thread
            self._debug_tick()           # countdown while listening, else heartbeat

    def _sync_visibility(self) -> None:
        """Mirror the window's minimised state for the poller (Tk thread only).

        Tk must not be asked for window state from the poller thread, so pump()
        keeps this cached flag fresh; restoring the window refreshes at once so
        the card is never stale when it comes back.
        """
        if self.headless:
            return
        try:
            hidden = self.root.state() == "iconic"
        except tk.TclError:
            return
        if hidden == self._hidden:
            return
        self._hidden = hidden
        self.debug(f"window {'minimised' if hidden else 'restored'}: "
                   f"{'polling backs off' if hidden else 'refreshing now'}")
        if not hidden:
            self.refresh_now()

    def _hotwords(self) -> str:
        """Titles fed to the recognizer so it hears song names correctly.

        This song and the next one, then the user's most-played songs: Whisper
        misheard "[SONG]" as "[MISHEARD SONG]", which no amount of matching can undo
        once the wrong words are written down.
        """
        parts = [self._now_title, self._next_title]
        try:
            parts.append(sc.hotword_titles(5))
        except Exception:  # noqa: BLE001 - biasing is best-effort
            pass
        seen: set[str] = set()
        titles: list[str] = []
        for part in parts:
            for chunk in str(part).split(","):
                chunk = chunk.strip()
                key = chunk.casefold()
                if chunk and key not in seen and key not in {"nothing playing", "queue empty"}:
                    seen.add(key)
                    titles.append(chunk)
        return ", ".join(titles)[:140]

    def _fit_soon(self) -> None:
        """Queue one title fit for the next idle moment (never inside a callback)."""
        if self._fit_pending:
            return
        self._fit_pending = True
        self.root.after_idle(self._fit_titles)

    def _fit_titles(self) -> None:
        """Keep the two titles a clear gap apart, fading anything near the edge.

        The now-playing name is 11 pt bold and the up-next name is 8 pt, so both
        are measured in pixels against the space the card actually has: the
        up-next block may take at most NEXT_SHARE of the card, and what is left
        must still clear TITLE_GAP_CHARS characters of the title font before the
        now-playing name may use it. Once text comes within TITLE_EDGE_REACH of
        that limit it is cut earlier with '...' and its tail fades into the panel
        (FadeLabel), so it never gets hard-clipped by the side of its box.
        """
        self._fit_pending = False
        if not hasattr(self, "track") or self.right.winfo_width() <= 1:
            return
        card = self.right.winfo_width()
        gap = self._track_font.measure("n") * TITLE_GAP_CHARS
        budget = max(0, int(card * NEXT_SHARE) - NEXT_ART - 5)    # up-next text room
        next_shown = (QUEUE_EMPTY_TITLE if self._next_title == QUEUE_EMPTY
                      else self._next_title)
        self.next_title.configure(text=next_shown)
        self.next_artist.configure(text=self._next_artist)
        self.next_title.fit(budget)
        self.next_artist.fit(budget)
        self.root.update_idletasks()          # the up-next block just changed width
        room = max(0, self.next_block.winfo_x() - gap)
        shown = NO_TRACK_TITLE if self._now_title == NO_TRACK else self._now_title
        self.track.configure(text=shown)
        self.artist.configure(text=self._now_artist)
        self.track.fit(room)
        self.artist.fit(room)

    def update_now(self, data: dict) -> None:
        text_changed = (data["title"] != self._now_title
                        or data["artists"] != self._now_artist)
        self._now_title = data["title"]
        self._now_artist = data["artists"]
        self.track.configure(text=NO_TRACK_TITLE if data["title"] == NO_TRACK
                             else data["title"])
        self.artist.configure(text=data["artists"])
        uri = data.get("uri") or ""
        self._track_uri = uri
        if uri and uri in self._cancel_on_play:
            # an `undo` removed this queued song: skip it the moment it starts
            self._cancel_on_play.discard(uri)
            self._skip_guard.add(uri)       # ...and never count it as a user skip
            threading.Thread(target=self._undo_skip, args=(uri,), daemon=True).start()
            self.write(f"skipped {data['title']} (undo removed it from the queue)", "info")
        if uri and (not self._track_history
                    or self._track_history[-1][0] != uri):
            self._track_history.append((uri, data["title"]))
            del self._track_history[:-8]      # prev/replay only need a few steps back
            self._fast_until = time.monotonic() + POLL_FAST_WINDOW   # new song: go fast
            self.debug(f"track changed: {data['title']!r} - {data['artists']}")
        # Skip tracking: a track abandoned well before its end counts as a skip.
        # The stored progress is the last value seen for the *previous* track.
        # A track skipped by undo is not a skip the user chose, so it is left out.
        if self._track_state and uri and uri != self._track_state["uri"]:
            old = self._track_state
            guarded = old.get("uri") in self._skip_guard
            if guarded:
                self._skip_guard.discard(old.get("uri"))
            elif old.get("duration") and old.get("progress", 0) < old["duration"] * 0.85:
                sc.log_skip({"at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                             "uri": old.get("uri", ""), "title": old.get("title", ""),
                             "artists": old.get("artists", ""),
                             "progress_ms": old.get("progress", 0),
                             "duration_ms": old.get("duration", 0)})
        self._track_state = {"uri": data.get("uri") or "", "title": data["title"],
                             "artists": data["artists"], "progress": data["progress"],
                             "duration": data["total"]}
        self._total_ms = data["total"]
        self._progress_ms = data["progress"]
        if isinstance(data.get("volume"), int):
            self._volume = data["volume"]
            if self._volume > 0:
                # Keep the engine's unmute memory on the loudness actually in use,
                # so M (or `mute off`) restores what this session last heard.
                sc._LAST_VOLUME["value"] = self._volume
        if data.get("repeat"):
            self._repeat_state = data["repeat"]
        if data.get("shuffle") is not None:
            self._shuffle_state = bool(data["shuffle"])
        was_playing = self._playing
        self._playing = data["playing"]
        if self._playing != was_playing:
            self._sync_motion()        # background drift follows play/pause
        self._allow_prev = bool(data.get("allow_prev", True))
        self._allow_next = bool(data.get("allow_next", True))
        self._sync_play_btn()
        self._sync_transport()
        self._synced = time.monotonic()
        self._show_progress()
        if data["title"] == "nothing playing":
            self._next_title = self._next_artist = ""
            self.next_title.configure(text="")
            self.next_artist.configure(text="")
            self.clear_next_art()
        if text_changed:
            self._fit_soon()          # only when a title/artist actually changed
        if data["art"] and data["art"] != self.art_url:
            self.art_url = data["art"]
            threading.Thread(target=self.load_art, args=(data["art"],), daemon=True).start()

    def open_current_on_spotify(self, _event=None) -> "str":
        """Clicking the album cover opens the playing track on open.spotify.com.

        That click is the link back to the Spotify content shown on the card
        (required whenever Spotify metadata and artwork are displayed).
        """
        url = sc.spotify_web_url(getattr(self, "_track_uri", ""))
        if url:
            webbrowser.open(url)
        return url

    def update_next(self, data: dict) -> None:
        """The faded up-next preview on the right of the card, with its position.

        `total` is how many songs are queued; the preview is always the first of
        them, so the caption reads "Up Next... [1/N]" and plain "Up Next..." when
        nothing is queued.

        Spotify's queue endpoint merges the manually queued items with the
        upcoming tracks of the album/playlist being played (up to 20), so the
        first entry really is the next thing that will play.

        There is no character cap here: _fit_titles() shortens both titles in
        pixels, which is the only way to guarantee they stay apart.
        """
        total = int(data.get("total") or 0)
        position = max(1, int(data.get("position") or 1))
        self.next_caption.configure(
            text=f"Up Next... [{position}/{total}]" if total else "Up Next...")
        new_title = data.get("title") or QUEUE_EMPTY
        new_artist = data.get("artists") or ""
        text_changed = (new_title != self._next_title or new_artist != self._next_artist)
        self._next_title, self._next_artist = new_title, new_artist
        key = (self._next_title, self._next_artist, total, position)
        if key != self._next_debug_key:
            self._next_debug_key = key
            label = f" [{position}/{total}]" if total else ""
            self.debug(f"up next: {self._next_title!r}"
                       f"{(' - ' + self._next_artist) if self._next_artist else ''}{label}")
        self.next_title.configure(
            text=QUEUE_EMPTY_TITLE if self._next_title == QUEUE_EMPTY else self._next_title)
        self.next_artist.configure(text=self._next_artist)
        if text_changed:
            self._fit_soon()
        art = data.get("art")
        if not art:
            self.clear_next_art()      # nothing queued: no stale cover left behind
        elif art != self._next_art_url:
            self._next_art_url = art
            self.next_art_holder.configure(bg=PANEL2)
            self.next_art.configure(bg=PANEL2)
            threading.Thread(target=self.load_next_art, args=(art,), daemon=True).start()

    def clear_next_art(self) -> None:
        """Blank the preview cover and its placeholder when no song is queued.

        Runs on every idle update, deliberately: the placeholder frame is created
        with the PANEL2 tint at build time, so an early return here would leave a
        visible empty square whenever the preview has never held a cover.
        """
        self._next_art_url = None
        self.next_art_img = None
        self.next_art.configure(image="", text="", bg=PANEL)
        self.next_art_holder.configure(bg=PANEL)

    def _show_progress(self) -> None:
        """Repaint the bar from the last poll, adjusted for time since it."""
        if not self._total_ms:
            self._draw_progress()
            return
        elapsed = (time.monotonic() - self._synced) * 1000 if self._playing else 0
        self._progress_pct = min(1.0, (self._progress_ms + elapsed) / self._total_ms)
        self._draw_progress()

    def _tick_progress(self) -> None:
        """Move the bar and its playhead four times a second between polls.

        Elapsed time is measured from the moment of the last poll, so the needle
        tracks the track instead of jumping every two seconds. While paused the
        bar cannot move, so the tick does nothing until playback resumes (each
        poll already repaints through update_now).
        """
        self.root.after(250, self._tick_progress)   # reschedule first
        if self._playing:
            self._show_progress()

    def load_next_art(self, url: str) -> None:
        try:
            from PIL import Image, ImageTk

            raw = urllib.request.urlopen(url, timeout=10).read()
            image = Image.open(io.BytesIO(raw)).convert("RGB")
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
            image = image.resize((NEXT_ART, NEXT_ART), resample)
            self.events.put(("next_art", ImageTk.PhotoImage(image, master=self.root)))
        except Exception:  # noqa: BLE001 - art is cosmetic
            pass

    def load_art(self, url: str) -> None:
        try:
            from PIL import Image, ImageTk

            raw = urllib.request.urlopen(url, timeout=10).read()
            original = Image.open(io.BytesIO(raw)).convert("RGB")
            colors = extract_palette(original)      # glow colours for the backdrop
            image = original
            size = self._art_px
            if image.size != (size, size):
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
                image = image.resize((size, size), resample)
            self.art_source = url
            self.events.put(("art", ImageTk.PhotoImage(image, master=self.root)))
            self.events.put(("palette", colors))
        except Exception:  # noqa: BLE001 - art is cosmetic
            pass

    # ----------------------------------------------------------------- tray
    def _start_tray(self) -> None:
        """Headless mode: the only interface is the tray icon (same logo) with Exit."""
        try:
            import pystray
            from PIL import Image
        except ImportError as exc:
            self.write(f"tray icon needs pystray ({exc}) - run: pip install -r requirements.txt", "err")
            return
        try:
            image = Image.open(sc.HERE / "branding" / "curator.ico")
        except Exception as exc:  # noqa: BLE001 - the icon is cosmetic
            self.debug(f"tray icon image failed: {exc}")
            image = None
        try:
            self._tray = pystray.Icon(
                "Curator", image, "Curator - voice commands",
                menu=pystray.Menu(pystray.MenuItem("Exit", self._tray_exit)))
            self._tray.run_detached()          # its own message loop, beside Tk's
            self.debug("tray icon started (Exit closes Curator)")
        except Exception as exc:  # noqa: BLE001 - the tray must never kill the app
            self._tray = None
            self.write(f"tray icon failed: {exc}", "err")

    def _tray_exit(self, _icon=None, _item=None) -> None:
        """Tray menu > Exit: called on pystray's thread, so hand it to Tk's."""
        try:
            self.root.after(0, self.quit)
        except Exception:  # noqa: BLE001 - window already gone
            pass

    # ----------------------------------------------------------------- exit
    def quit(self) -> None:
        if self._quitted:
            return
        self._quitted = True
        self.debug("--- quit ---")
        tray, self._tray = getattr(self, "_tray", None), None
        if tray is not None:
            try:
                tray.stop()
            except Exception:  # noqa: BLE001 - shutdown must never fail
                pass
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        # Every recurring tick (pump, key poller, progress, mic, borderless...)
        # would otherwise fire after the window is gone and spray
        # "invalid command name" into the log, so cancel them all first.
        try:
            for task in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(task)
        except Exception:  # noqa: BLE001 - shutdown must never fail
            pass
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001 - already destroyed
            pass


def _log_startup_error() -> None:
    """Write a launch traceback where a pythonw launch cannot lose it."""
    try:
        import traceback

        path = Path(__file__).resolve().parent / "snapshots" / "startup-error.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} launch failed =====\n")
            traceback.print_exc(file=handle)
    except OSError:
        pass


def main() -> int:
    """Entry point: anything that kills the launch is logged before it vanishes."""
    try:
        return _run()
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - pythonw would swallow it silently
        _log_startup_error()
        raise


def _run() -> int:
    sc.require_windows()                   # Windows 10+ only
    set_app_id()                           # before Tk: the taskbar button uses this
    if not close_other_instances():        # only one curator at a time
        return 0
    if setup_wizard.needs_setup():
        # First run (no Client ID) or no saved login yet: the wizard collects the
        # Client ID, signs in and offers the library index. Closing it quits.
        if not setup_wizard.run_setup():
            return 0
    previous = previous_window()           # captured before Tk maps anything
    # Headless (tray-only, voice commands): --headless, or Settings > headless.
    headless = "--headless" in sys.argv[1:]
    if not headless:
        try:
            headless = bool(sc.load_config().get("headless"))
        except Exception:  # noqa: BLE001 - CuratorApp reports the real config error
            headless = False
    root = tk.Tk()
    if headless:
        root.withdraw()                    # never mapped: no window, no taskbar button
    try:
        app = CuratorApp(root, headless=headless)
    except sc.SpotifyError as exc:         # first run: no Client ID in config.json yet
        root.withdraw()
        messagebox.showerror(
            "Curator - setup needed",
            f"{exc}\n\nSee SETUP.md for the 4 setup steps (takes about 3 minutes).")
        root.destroy()
        return 1
    if not headless and ("--editor" in sys.argv[1:] or "--appearance" in sys.argv[1:]):
        root.after(400, app.open_editor)   # open straight into the visual editor
    if not headless:
        root.after(650, lambda: hand_focus_back(previous))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())





