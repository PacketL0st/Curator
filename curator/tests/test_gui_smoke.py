"""Smoke tests: the window builds, and the pieces the GUI depends on behave."""
from __future__ import annotations

import datetime
import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

# Tk tests create real windows. On Windows this re-launches the whole script on a
# private hidden desktop before Tk starts, so test windows can never appear on
# the user's desktop, add taskbar buttons there, or change focus. Direct runs
# isolate themselves automatically; CI and CURATOR_SHOW_TEST_WINDOWS=1 skip it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _quiet_test import run_on_hidden_desktop   # noqa: E402

if __name__ == "__main__":
    run_on_hidden_desktop(__file__)

import tkinter as tk                    # noqa: E402
from tkinter import font as tkfont      # noqa: E402

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import curator_gui as gui          # noqa: E402

# --- Windows must never appear on screen during a test run -------------------
# Even on the hidden desktop every window is parked far off-screen BEFORE its
# first map, while still being a real Tk/Win32 window: geometry, Win32 rects,
# panels beside the curator, log expansion all behave exactly as on screen.
# Set CURATOR_SHOW_TEST_WINDOWS=1 to watch a test on screen while working on visuals.
OFF_X, OFF_Y = -4000, -4000
REAL_PLACE = gui.place          # the genuine place(), for the position unit test
if os.environ.get("CURATOR_SHOW_TEST_WINDOWS") != "1":
    gui.virtual_screen = lambda: (OFF_X - 2000, OFF_Y - 2000, 6000, 6000)
    gui.work_area = lambda win: (OFF_X - 2000, OFF_Y - 2000, 0, 0)

    def _offscreen_place(window, geometry, bias=0.5, **kw):
        """place(), but parked off-screen from the very first map (no flash).

        Accepts (and ignores) the position/last keywords the app passes now.
        """
        try:
            width, height = (int(part) for part in str(geometry).lower().split("x", 1))
        except (TypeError, ValueError):
            window.geometry(str(geometry))
            return None
        width, height = max(gui.MIN_W, width), max(gui.MIN_H, height)
        gui.set_window_rect(window, OFF_X, OFF_Y, width, height)
        return OFF_X, OFF_Y, width, height

    gui.place = _offscreen_place


class _SilentSession:
    """Stands in for sc.Session: no config file, no token file, no network."""

    def __init__(self, config: dict):
        self.config = config
        self.token: dict = {}

    def access_token(self) -> str:
        return "test-token"

    def request(self, method: str, path: str, **kw):
        return {}


class WindowSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # No real processes during tests: a leaked listener keeps the single-instance
        # mutex and blocks the app's own listener afterwards.
        cls._original = gui.CuratorApp.start_voice
        cls._original_restart = gui.CuratorApp.restart_listener
        cls._original_numpad = gui.CuratorApp._start_numpad_watch
        # config.json and the token are git-ignored, so a fresh clone (and CI) has
        # neither. The window must be testable without a real Spotify app.
        cls._original_config = gui.sc.load_config
        cls._original_session = gui.sc.Session
        gui.sc.load_config = lambda: {"client_id": "test", "redirect_port": 8888,
                                      "description_prefix": "Another banger..."}
        gui.sc.Session = _SilentSession
        gui.CuratorApp.start_voice = lambda self: None
        gui.CuratorApp.restart_listener = lambda self: None
        # no global low-level keyboard hook during tests (the live Curator owns one)
        gui.CuratorApp._start_numpad_watch = lambda self: None

    @classmethod
    def tearDownClass(cls):
        gui.CuratorApp.start_voice = cls._original
        gui.CuratorApp.restart_listener = cls._original_restart
        gui.CuratorApp._start_numpad_watch = cls._original_numpad
        gui.sc.load_config = cls._original_config
        gui.sc.Session = cls._original_session

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:        # headless runner (CI): skip, do not fail
            self.skipTest(f"no display: {exc}")
        self.app = gui.CuratorApp(self.root)
        self.app._wake = False           # each test starts with the input window closed
        self.app._sync_mic_btn()
        # the listener control file is never touched in a test (the live listener
        # would read it): record what the app would have told the listener instead
        self.controls: list[str] = []
        self.app._write_control = self.controls.append
        self.root.update_idletasks()
        # The poller thread started in __init__ queues its own first tick; drop it so
        # a test only sees the events it triggers itself.
        while True:
            try:
                self.app.events.get_nowait()
            except queue.Empty:
                break

    def tearDown(self):
        self.app.quit()

    def test_window_reports_the_app_icon_to_windows(self):
        # `iconbitmap(default=...)` alone left WM_GETICON at 0, so the taskbar
        # fell back to pythonw's own icon. The window must carry one of its own.
        import ctypes
        user32 = ctypes.windll.user32
        user32.SendMessageW.restype = ctypes.c_void_p
        self.root.update_idletasks()
        hwnd = user32.GetParent(int(self.root.winfo_id())) or int(self.root.winfo_id())
        self.assertTrue(user32.SendMessageW(hwnd, 0x7F, 1, 0), "no big icon set")
        self.assertTrue(user32.SendMessageW(hwnd, 0x7F, 0, 0), "no small icon set")

    def test_gui_tests_isolate_their_windows_on_a_private_desktop(self):
        # Regression: running the suite used to map a real Curator window per
        # test on the user's desktop, flashing the taskbar and stealing focus.
        import _quiet_test as quiet
        self.assertTrue(quiet.should_isolate({}, "nt"))
        self.assertFalse(quiet.should_isolate({quiet.DESKTOP_ENV: "CuratorTest-1"}, "nt"))
        self.assertFalse(quiet.should_isolate({"CI": "true"}, "nt"))
        self.assertFalse(quiet.should_isolate({quiet.SHOW_ENV: "1"}, "nt"))
        self.assertFalse(quiet.should_isolate({}, "posix"))
        if os.name == "nt" and not os.environ.get("CI") \
                and os.environ.get(quiet.SHOW_ENV) != "1":
            desktop = os.environ.get(quiet.DESKTOP_ENV)
            self.assertTrue(desktop, "GUI tests were not moved to a private desktop")
            self.assertEqual(quiet.current_desktop_name(), desktop)

    def test_all_the_parts_exist(self):
        for name in ("track", "artist", "progress", "log", "entry", "mic_btn",
                     "log_btn", "play_btn", "shuffle_btn", "repeat_btn", "prev_btn",
                     "next_btn", "vol_btn", "vol_label", "next_title", "next_artist",
                     "status", "dot"):
            self.assertTrue(hasattr(self.app, name), name)
        self.assertEqual(self.app.title_label.cget("text"), "Curator")

    def test_play_button_follows_the_player_state(self):
        self.app._playing = True
        self.app._sync_play_btn()
        self.assertEqual(self.app.play_btn.icon, "pause")
        self.app._playing = False
        self.app._sync_play_btn()
        self.assertEqual(self.app.play_btn.icon, "play")

    def test_transport_icon_is_centred_in_its_button(self):
        # the whole point of drawing the icons: exact centring, not font metrics.
        # Every transport icon is now a PIL image (4x supersampled) placed at the
        # button centre, so its bbox is symmetric by construction. NUDGE remains
        # only for the no-PIL Tk fallback (measured from captured pixels: prev and
        # next needed a nudge, play did not, pause (1, 1)).
        self.assertEqual(gui.IconButton.NUDGE,
                         {"prev": (1, 1), "next": (0, 1), "play": (0, 0), "pause": (1, 1)})
        self.root.update_idletasks()
        for button in (self.app.shuffle_btn, self.app.prev_btn, self.app.play_btn,
                       self.app.next_btn, self.app.repeat_btn):
            items = button.find_all()
            self.assertEqual(len(items), 1, "one rendered icon per button")
            self.assertEqual(button.type(items[0]), "image",
                             "the icon is the antialiased PIL image, not a Tk polygon")
            box = button.bbox("all")
            self.assertIsNotNone(box)
            left, top, right, bottom = box
            self.assertAlmostEqual((left + right) / 2, button.WIDTH / 2, delta=1.5)
            self.assertAlmostEqual((top + bottom) / 2, button.HEIGHT / 2, delta=1.5)

    def test_toggle_playing_picks_the_opposite_action(self):
        calls: list[str] = []
        self.app.playback = calls.append          # don't touch Spotify in a test
        self.app._playing = True
        self.app.toggle_playing()
        self.app._playing = False
        self.app.toggle_playing()
        self.assertEqual(calls, ["pause", "play"])

    def test_window_size_comes_from_the_theme(self):
        width, height = (int(part) for part in gui.WINDOW.lower().split("x", 1))
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()),
                         (width, height))

    def test_launch_reveals_the_window_borderless_then_fades_it_in(self):
        # The window is built hidden and transparent; what appears is already the
        # final borderless frame at the theme size - only its opacity changes, so
        # there is no default-sized white frame that then shrinks.
        width, height = (int(part) for part in gui.WINDOW.lower().split("x", 1))
        self.assertTrue(self.root.winfo_ismapped(), "revealed once the build is done")
        self.assertTrue(getattr(self.root, "_frame_stripped", False),
                        "borderless before it is ever visible")
        self.assertLess(float(self.root.attributes("-alpha")), 1.0,
                        "the reveal starts transparent and fades in")
        self.assertEqual(gui.window_rect(self.root)[2:], (width, height),
                         "the first visible frame is the final size - no shrink")
        deadline = time.time() + 1.5
        while time.time() < deadline and float(self.root.attributes("-alpha")) < 1.0:
            self.root.update()
            time.sleep(0.005)
        self.assertEqual(float(self.root.attributes("-alpha")), 1.0,
                         "the fade ends fully opaque")
        self.assertEqual(gui.window_rect(self.root)[2:], (width, height))

    def test_window_is_hidden_and_transparent_while_it_is_built(self):
        seen: dict = {}
        original_build = gui.CuratorApp._build

        def spy_build(app):
            seen["mapped"] = bool(app.root.winfo_ismapped())
            seen["alpha"] = float(app.root.attributes("-alpha"))
            return original_build(app)

        gui.CuratorApp._build = spy_build
        root = tk.Tk()
        try:
            app = gui.CuratorApp(root)
            try:
                self.assertFalse(seen["mapped"], "nothing is on screen during the build")
                self.assertEqual(seen["alpha"], 0.0,
                                 "and it is transparent if Tk maps it anyway")
                self.assertTrue(root.winfo_ismapped(), "shown once the build is done")
            finally:
                app.quit()
        finally:
            gui.CuratorApp._build = original_build
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_identical_rows_do_not_spam_the_log(self):
        # a retry loop used to fill the box with the same red line
        self.app._feed_add("  another listener is already running", "err")
        self.app._feed_add("  another listener is already running", "err")
        self.app._feed_add("  another listener is already running", "err")
        self.assertEqual(len(self.app.feed), 1)
        self.app._feed_last = 0.0                 # allow the same text later
        self.app._feed_add("  another listener is already running", "err")
        self.assertEqual(len(self.app.feed), 2)

    def test_log_keeps_more_than_it_shows(self):
        for index in range(20):
            self.app._feed_add(f"row {index}", "info")
        self.assertEqual(len(self.app.feed), 20)

    def test_log_button_expands_to_the_newest_99_rows(self):
        for index in range(150):
            self.app._feed_add(f"row {index}", "info")
        time.sleep(0.25)                  # let the borderless pass land first
        self.root.update()
        compact = gui.window_rect(self.root)
        self.app.toggle_log()
        self.root.update()
        self.assertTrue(self.app._log_expanded)
        rows = self.app.log.get("1.0", "end-1c").splitlines()
        self.assertEqual(len(rows), gui.FEED_EXPANDED)
        self.assertEqual((rows[0], rows[-1]), ("row 51", "row 149"))
        expanded = gui.window_rect(self.root)
        self.assertGreater(expanded[3], compact[3])
        self.assertEqual(expanded[2], compact[2])
        _left, _top, _right, bottom = gui.work_area(self.root)
        self.assertLessEqual(expanded[1] + expanded[3], bottom)
        self.assertEqual(self.app.log_btn.cget("bg"),
                         gui.blend(gui.ACCENT2, gui.PANEL2, 0.25))

    def test_log_button_collapses_back_to_the_compact_window(self):
        for index in range(150):
            self.app._feed_add(f"row {index}", "info")
        time.sleep(0.25)
        self.root.update()
        compact = gui.window_rect(self.root)
        self.app.toggle_log()
        self.root.update()
        self.app.toggle_log()
        self.root.update()
        self.assertFalse(self.app._log_expanded)
        self.assertEqual(gui.window_rect(self.root), compact)
        self.assertEqual(len(self.app.log.get("1.0", "end-1c").splitlines()), 150)
        self.assertEqual(self.app.log_btn.cget("bg"), gui.button_face())
        time.sleep(0.1)                   # the 30 ms pin-to-newest callback lands
        self.root.update()
        self.assertGreaterEqual(self.app.log.yview()[1], 0.999)

    def test_setting_names_have_explanatory_tooltips(self):
        def tips_of(widget):
            return [child for child in widget.winfo_children()
                    if isinstance(child, tk.Toplevel)]

        self.app.open_settings()
        win = self.app.settings_win
        deadline = time.time() + 1.0
        while time.time() < deadline and not win.winfo_ismapped():
            self.root.update()
            time.sleep(0.01)
        self.assertTrue(win.winfo_ismapped(), "settings panel never mapped")
        wanted = ("Input Device", "Hold Key", "Works From", "Whisper Model",
                  "Activation Phrases", "Wake Level", "Pause (ms)",
                  "Debug on Startup", "Auto-Update", "Headless")
        found = {}
        stack = [win]
        while stack:
            widget = stack.pop()
            if isinstance(widget, tk.Label) and widget.cget("text") in wanted:
                found[widget.cget("text")] = widget
            stack.extend(widget.winfo_children())
        self.assertEqual(set(found), set(wanted))
        for name, label in found.items():
            self.assertTrue(label.bind("<Enter>"), f"{name} has no hover tooltip")
            tip = getattr(label, "_tooltip", None)
            self.assertIsNotNone(tip, f"{name} has no tooltip object")
            self.assertGreater(len(tip.text), 60, f"{name} tooltip says too little")
        # opening the tooltip on a setting name must really show its explanation
        label = found["Wake Level"]
        tip = label._tooltip
        tip._show()
        self.root.update()
        tips = tips_of(label)
        self.assertTrue(tips, "the 'Wake Level' tooltip did not appear")
        text = ""
        inner = [tips[0]]
        while inner:
            widget = inner.pop()
            if isinstance(widget, tk.Label):
                text = widget.cget("text")
            inner.extend(widget.winfo_children())
        self.assertIn("listening", text)
        tip._hide()
        self.assertEqual(tips_of(label), [])

    def test_two_titles_never_touch(self):
        self.app.update_now({"title": "A Very Long Track Title That Keeps Going",
                             "artists": "Test Artist", "total": 161000, "progress": 1000,
                             "playing": True, "uri": "spotify:track:x", "art": None})
        self.app.update_next({"title": "Another Extremely Long Up Next Title That Keeps Going",
                              "artists": "A Very Long Artist Name For The Preview",
                              "art": None})
        for _ in range(4):
            self.root.update()
        gap = self.app.next_block.winfo_x() - self.app._track_font.measure(
            self.app.track.cget("text"))
        self.assertGreaterEqual(gap, self.app._track_font.measure("n") * 5)
        self.assertTrue(self.app.track.cget("text").endswith("..."))
        self.assertTrue(self.app.track._fade)
        self.assertTrue(self.app.next_title.cget("text").endswith("..."))
        self.assertTrue(self.app.next_title._fade)

    def test_edge_text_shrinks_with_ellipsis_and_fades_before_the_edge(self):
        font = self.app._track_font
        text = "A Very Long Track Title That Ends In Part 2)"
        # Stopping comfortably short of the limit: untouched, no fade.
        shown, faded = gui.clip_text_faded(text, font, font.measure(text) + 60)
        self.assertEqual((shown, faded), (text, False))
        # Within reach of the edge: cut earlier with "...", kept clear by the pad.
        avail = font.measure(text) + 12
        shown, faded = gui.clip_text_faded(text, font, avail)
        self.assertTrue(faded, "text reaching the edge must fade")
        self.assertTrue(shown.endswith("..."), shown)
        self.assertNotEqual(shown, text)
        self.assertLessEqual(font.measure(shown), avail - gui.TITLE_EDGE_PAD + 1)

    def test_now_playing_title_fades_instead_of_clipping_at_its_box_edge(self):
        self.app.update_now({"title": "A Very Long Track Title That Ends In Part 2)",
                             "artists": "Test Artist", "total": 161000, "progress": 1000,
                             "playing": True, "uri": "spotify:track:x", "art": None})
        self.app.update_next({"title": "", "artists": "", "art": None, "total": 0})
        for _ in range(4):
            self.root.update()
        self.assertIsInstance(self.app.track, gui.FadeLabel)
        shown = self.app.track.cget("text")
        self.assertTrue(shown.endswith("..."), shown)
        self.assertNotIn("2)", shown, "the old hard-cut tail must be gone")
        self.assertTrue(self.app.track._fade)
        room = self.app.next_block.winfo_x() - self.app._track_font.measure("n") * 5
        self.assertLessEqual(self.app._track_font.measure(shown),
                             room - gui.TITLE_EDGE_PAD + 1)
        items = [item for item in self.app.track.find_all()
                 if self.app.track.type(item) == "text"]
        fills = [self.app.track.itemcget(item, "fill") for item in items]
        self.assertEqual(fills[0], gui.FG)
        self.assertNotEqual(fills[-1], gui.FG, "the tail must be faded")

        def rgb(colour):
            return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))

        def close(a, b):
            return sum(abs(x - y) for x, y in zip(rgb(a), rgb(b)))

        self.assertLess(close(fills[-1], gui.PANEL), close(fills[-1], gui.FG),
                        "the tail should blend toward the card background")

    def test_short_title_keeps_full_text_and_no_fade(self):
        self.app.update_now({"title": "New", "artists": "A", "total": 1000,
                             "progress": 0, "playing": True,
                             "uri": "spotify:track:new", "art": None})
        self.root.update()
        self.assertEqual(self.app.track.cget("text"), "New")
        self.assertFalse(self.app.track._fade)

    def test_transport_is_inert_when_spotify_forbids_the_skip(self):
        calls: list[str] = []
        self.app.playback = calls.append
        self.app._allow_prev = False
        self.app._sync_transport()
        self.assertFalse(self.app.prev_btn.enabled)
        self.app.prev_btn._down()
        self.app.prev_btn._up()
        self.assertEqual(calls, [])          # greyed out and inert
        self.app._allow_prev = True
        self.app._sync_transport()
        self.assertTrue(self.app.prev_btn.enabled)

    def _inline_player_writes(self) -> None:
        """Run _run_player's worker inline, so button tests need no threads."""
        def inline(run, action):
            try:
                self.app.events.put(("ok", run(self.app.session)))
            except (gui.sc.SpotifyError, gui.sc.PlanError) as exc:
                self.app.events.put(("err", str(exc)))
        self.app._run_player = inline

    def test_shuffle_button_flips_shuffle_and_is_undoable(self):
        calls: list[str] = []
        original = gui.sc._do
        gui.sc._do = lambda action, session, amount=10: (
            calls.append(action), f"shuffle {'on' if action == 'shuffleon' else 'off'}")[1]
        self.addCleanup(setattr, gui.sc, "_do", original)
        self._inline_player_writes()
        self.app._shuffle_state = False
        self.app.toggle_shuffle()
        self.assertEqual(calls, ["shuffleon"])
        self.assertEqual(self.app._undo[-1], {"kind": "shuffle", "shuffle": False},
                         "undo remembers the old shuffle state")
        self.app._shuffle_state = True
        self.app.toggle_shuffle()
        self.assertEqual(calls, ["shuffleon", "shuffleoff"])
        self.app._sync_transport()
        self.assertTrue(self.app.shuffle_btn.lit)
        self.app._shuffle_state = False
        self.app._sync_transport()
        self.assertFalse(self.app.shuffle_btn.lit)

    def test_repeat_button_cycles_off_all_one_and_swaps_the_icon(self):
        modes: list[str] = []
        original = gui.sc._repeat
        gui.sc._repeat = lambda session, mode: (modes.append(mode), f"repeat {mode}")[1]
        self.addCleanup(setattr, gui.sc, "_repeat", original)
        self._inline_player_writes()
        self.app._repeat_state = "off"
        for _ in range(3):
            self.app.cycle_repeat()
            self.app._repeat_state = modes[-1]      # what the poller would report next
        self.assertEqual(modes, ["context", "track", "off"])
        self.assertEqual(self.app._undo[-1], {"kind": "repeat", "repeat": "track"},
                         "undo remembers the state before the last click")
        for mode, icon, lit in (("off", "repeat", False), ("context", "repeat", True),
                                ("track", "repeat-one", True)):
            self.app._repeat_state = mode
            self.app._sync_transport()
            self.assertEqual(self.app.repeat_btn.icon, icon, mode)
            self.assertEqual(self.app.repeat_btn.lit, lit, mode)

    def test_volume_readout_and_mute_button_live_in_the_header(self):
        muted: list[bool] = []
        original = gui.sc._mute
        gui.sc._mute = lambda session, on: (muted.append(on), f"volume {0 if on else 50}%")[1]
        self.addCleanup(setattr, gui.sc, "_mute", original)
        self._inline_player_writes()
        self.root.update()
        self.assertIs(self.app.vol_box.master, self.app.head, "the volume block is in the header")
        self.assertGreater(self.app.vol_box.winfo_rootx(), self.app.clock_box.winfo_rootx(),
                           "it sits right of the clock")
        self.app._volume = 37
        self.app._sync_volume_ui()
        self.assertEqual(self.app.vol_label.cget("text"), "37%")
        self.app.toggle_mute()
        self.assertEqual(muted, [True], "sound on: M mutes")
        self.app._volume = 0
        self.app._sync_transport()
        self.assertEqual(self.app.vol_label.cget("text"), "0%")
        self.assertEqual(self.app.vol_btn.cget("fg"), gui.WARN, "M lights while muted")
        self.app.toggle_mute()
        self.assertEqual(muted, [True, False], "muted: M unmutes again")
        self.assertEqual(self.app._undo[-1], {"kind": "volume", "volume": 0})
        self.app.update_now({"title": "[SONG]", "artists": "[ARTIST]", "progress": 0,
                             "total": 1000, "playing": True, "uri": "spotify:track:v",
                             "art": None, "volume": 64, "repeat": "off", "shuffle": False})
        self.assertEqual(self.app.vol_label.cget("text"), "64%")
        self.assertEqual(gui.sc._LAST_VOLUME["value"], 64,
                         "unmute restores the loudness the poller last saw")

    def test_wake_phrase_is_stripped(self):
        self.assertIsNone(self.app.strip_wake("play [song]"))
        self.assertEqual(self.app.strip_wake("system command play [song]"), "play [song]")
        self.assertEqual(self.app.strip_wake("System command, skip ahead 30"), "skip ahead 30")
        self.assertEqual(self.app.strip_wake("system command"), "")
        self.assertEqual(self.app.strip_wake("system commands play [song]"), "play [song]")
        self.assertEqual(self.app.strip_wake("System, command: next"), "next")
        self.assertIsNone(self.app.strip_wake("ecosystem command play [song]"),
                          "must not match inside another word")
        # "hey spotify" is interchangeable with "system command"
        self.assertEqual(self.app.strip_wake("hey spotify play [song]"), "play [song]")
        self.assertEqual(self.app.strip_wake("Hey, Spotify: next"), "next")
        self.assertEqual(self.app.strip_wake("hey spotify"), "")

    def test_one_breath_system_command_play_is_queued_as_the_request(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.handle("System command, play [song].")
        self.root.update(); self.app.pump(); self.root.update()
        self.assertEqual(handled, ["play [song]"])
        self.assertTrue(self.app._wake, "the hands-free window still opens")

    def test_listening_window_runs_speech_without_the_catchphrase(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.set_wake(True)                 # "system command" opened the window
        self.app.handle("next")
        self.assertEqual(handled, ["next"])

    def test_listening_window_strips_the_catchphrase_when_it_is_there(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.set_wake(True)
        self.app.handle("system command next")
        self.assertEqual(handled, ["next"])

    def test_speech_is_ignored_while_the_window_is_closed(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.assertFalse(self.app._wake)
        self.app.handle("turn the lights off")      # heard in standby, not the activation phrase
        self.root.update(); self.app.pump()
        self.assertEqual(handled, [])
        self.assertFalse(any("turn the lights off" in text for text, _tag in self.app.feed),
                         "standby chatter must not be logged")

    def test_activation_phrase_heard_hands_free_opens_the_input_window(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.assertTrue(self.app._voice_on)         # listening for the phrase by default
        self.assertFalse(self.app._wake)
        self.app.handle("system command")           # spoken hands-free, no key held
        self.root.update(); self.app.pump(); self.root.update()
        self.assertTrue(self.app._wake, "hearing 'system command' must open the input window")
        self.assertEqual(handled, [])
        self.assertTrue(any("Listening" in text for text, _tag in self.app.feed))

    def test_activation_phrase_with_a_request_runs_it_and_opens_the_window(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.handle("system command next")      # hands-free, one breath
        self.root.update(); self.app.pump(); self.root.update()
        self.assertEqual(handled, ["next"])
        self.assertTrue(self.app._wake)

    def test_a_stuck_command_does_not_block_the_next_activation(self):
        # Voice requests run on the command worker, not the listener reader thread:
        # a request stuck in a slow Spotify call must not swallow the next phrase.
        started = threading.Event()
        release = threading.Event()
        original = self.app._handle

        def stuck(phrase):
            started.set()
            release.wait(5)

        self.app._handle = stuck
        try:
            before = time.monotonic()
            self.app.handle("system command play [song]", background=True)
            self.root.update(); self.app.pump()
            self.assertTrue(self.app._wake)
            self.assertTrue(started.wait(2), "the command never started")
            self.app._listen_until = time.monotonic() - 1     # let the window expire
            self.app.pump()
            self.assertFalse(self.app._wake)
            self.app.handle("system command", background=True)   # second activation
            self.root.update(); self.app.pump(); self.root.update()
            self.assertTrue(self.app._wake, "a stuck command must not block the phrase")
            self.assertLess(time.monotonic() - before, 3.0)
        finally:
            release.set()
            self.app._handle = original

    def test_typed_system_command_opens_the_input_window_instead_of_commands(self):
        opened: list = []
        self.app.open_commands = lambda: opened.append(True)
        self.assertFalse(self.app._wake)
        self.app.handle("system command", explicit=True)   # typed, or held key
        self.root.update(); self.app.pump(); self.root.update()
        self.assertTrue(self.app._wake, "system command must turn the mic on")
        self.assertGreater(self.app._listen_until, time.monotonic() + gui.LISTEN_SECONDS - 1)
        self.assertEqual(opened, [], "system command must not open the Commands window")
        self.assertTrue(any("Listening" in text for text, _tag in self.app.feed))

    def test_saying_system_command_again_keeps_the_window_open(self):
        self.app.set_wake(True)
        self.app._listen_until = time.monotonic() + 1
        self.app.handle("system command")
        self.root.update(); self.app.pump(); self.root.update()
        self.assertTrue(self.app._wake)
        self.assertGreater(self.app._listen_until, time.monotonic() + gui.LISTEN_SECONDS - 1)

    def test_hey_spotify_is_an_interchangeable_wake_phrase(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.handle("hey spotify play [song]")   # standby, one breath
        self.root.update(); self.app.pump(); self.root.update()
        self.assertEqual(handled, ["play [song]"])
        self.assertTrue(self.app._wake, "'hey spotify' must open the input window")

    def test_hey_spotify_alone_opens_the_window_with_the_same_row(self):
        handled: list[str] = []
        self.app._handle = handled.append
        before = len(self.app.feed)
        self.app.handle("Hey Spotify")               # spoken hands-free, no key held
        self.root.update(); self.app.pump(); self.root.update()
        new = [text.strip() for text, _tag in self.app.feed[before:]]
        self.assertEqual(new, ["Loop Opened - Listening"])
        self.assertTrue(self.app._wake)
        self.assertEqual(handled, [])

    def test_hey_spotify_works_typed_and_inside_the_open_window(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.set_wake(True)
        self.app.handle("hey spotify next")            # window open: phrase stripped
        self.app.set_wake(False)
        self.app.handle("hey spotify louder", explicit=True)   # typed / held key
        self.assertEqual(handled, ["next", "louder"])

    def test_hey_spotify_sound_alikes_activate_the_mic(self):
        # what the recognizer actually writes for a real voice: the wake phrase
        # must survive homophones and clipped syllables
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.handle("hey spotifi play [song]")      # standby, one breath
        self.root.update(); self.app.pump(); self.root.update()
        self.assertEqual(handled, ["play [song]"])
        self.assertTrue(self.app._wake)
        self.app.set_wake(False)
        self.app.handle("hey spot if I")                # the phrase alone
        self.root.update(); self.app.pump(); self.root.update()
        self.assertTrue(self.app._wake, "a sound-alike wake phrase must open the window")
        self.assertEqual(self.app.strip_wake("spodify next"), "next")

    def test_hotwords_never_bias_the_wake_phrase_in_standby(self):
        # Song-title hotwords help a request but pull the recognizer away from
        # the catchphrase: in standby the prompt carries no titles at all.
        seen: list = []
        original_local, original_cloud = gui.sc._local_transcribe, gui.sc._cloud_transcribe
        original_hot = self.app._hotwords
        self.app._hotwords = lambda: "TITLE ONE, TITLE TWO"
        gui.sc._local_transcribe = lambda clip, cfg, extra="": (seen.append(extra), "")[1]
        gui.sc._cloud_transcribe = lambda clip, cfg, extra="": ""

        class FakeProc:
            def __init__(self, lines):
                self.stdout = lines

        clip = Path(tempfile.gettempdir()) / "curator-test-clip.wav"
        clip.write_bytes(b"\0" * 100)
        try:
            self.app.set_wake(False)                        # standby
            self.app.read_listener(FakeProc([f"WAV={clip}\n", "END\n"]))
            self.app.set_wake(True)                         # window open: a request
            self.app.read_listener(FakeProc([f"WAV={clip}\n", "END\n"]))
        finally:
            gui.sc._local_transcribe = original_local
            gui.sc._cloud_transcribe = original_cloud
            self.app._hotwords = original_hot
            clip.unlink(missing_ok=True)
        self.assertEqual(seen, ["", "TITLE ONE, TITLE TWO"])

    def test_wake_phrase_writes_one_combined_row(self):
        before = len(self.app.feed)
        self.app.handle("system command")
        self.root.update(); self.app.pump(); self.root.update()
        new = [text.strip() for text, _tag in self.app.feed[before:]]
        self.assertEqual(new, ["Loop Opened - Listening"])
        self.assertTrue(self.app._wake)

    def test_window_closes_itself_when_nothing_is_heard(self):
        self.app.set_wake(True)
        self.app._listen_until = time.monotonic() - 1
        self.app.pump()
        self.assertFalse(self.app._wake)
        self.assertTrue(self.app._voice_on, "standby listening stays on after the window")
        self.assertEqual(self.controls, ["levels", "quiet"],
                         "levels on while the ring shows, quiet (still armed) when it closes")
        self.assertEqual(self.app.feed[-1][0].strip(), gui.LOOP_CLOSED_NOTE)
        self.assertEqual(gui.LOOP_CLOSED_NOTE, "Loop Closed")
        self.assertEqual(gui.WAKE_NOTE, "Loop Opened - Listening")

    def test_quiet_wake_closes_without_an_orphan_loop_closed_row(self):
        # "system command play" opens the window quietly (the request itself is the
        # feedback), so its timeout must not write a lone "Loop Closed" row.
        before = len(self.app.feed)
        self.app.wake_up(announce=False)
        self.assertTrue(self.app._wake)
        self.root.update(); self.app.pump(); self.root.update()
        self.assertEqual(len(self.app.feed), before, "a quiet wake writes no row")
        self.app._listen_until = time.monotonic() - 1
        self.app.pump()
        self.assertFalse(self.app._wake)
        self.assertEqual(len(self.app.feed), before, "nor does it write 'Loop Closed'")

    def test_announced_wake_after_a_quiet_one_still_writes_both_rows(self):
        before = len(self.app.feed)
        self.app.wake_up(announce=False)
        self.app.set_wake(False)                  # quiet close resets the flag
        self.app.wake_up(announce=True)
        self.root.update(); self.app.pump(); self.root.update()
        self.app._listen_until = time.monotonic() - 1
        self.app.pump()
        new = [text.strip() for text, _tag in self.app.feed[before:]]
        self.assertEqual(new, [gui.WAKE_NOTE, gui.LOOP_CLOSED_NOTE])

    def test_confirmed_writes_stay_green_and_unconfirmed_ones_turn_amber(self):
        self.app.write(f"liked it {gui.sc.CONFIRMED_MARK}", "ok")
        text, tag = self.app.feed[-1]
        self.assertEqual(tag, "ok", "a confirmed write keeps the green ok tag")
        self.assertEqual(text.strip(), f"Liked it {gui.sc.CONFIRMED_MARK}")
        self.app.write(f"liked it {gui.sc.UNCONFIRMED_MARK}", "ok")
        text, tag = self.app.feed[-1]
        self.assertEqual(tag, "warn", "an unconfirmed write ends in ✗ and is amber")
        self.assertEqual(text.strip(), f"Liked it {gui.sc.UNCONFIRMED_MARK}")
        self.assertEqual(self.app._feed_colours()["warn"], gui.WARN)
        # other tags are never recoloured just because of the mark
        self.app.write(f"liked it {gui.sc.UNCONFIRMED_MARK} again", "err")
        self.assertEqual(self.app.feed[-1][1], "err")

    def test_a_heard_request_pushes_the_deadline_out(self):
        original = gui.sc._do
        gui.sc._do = lambda action, session: action
        self.app.set_wake(True)
        self.app._listen_until = time.monotonic() + 1
        try:
            self.app.handle("louder")
            self.root.update(); self.app.pump(); self.root.update()
        finally:
            gui.sc._do = original
        self.assertGreater(self.app._listen_until, time.monotonic() + gui.LISTEN_SECONDS - 1)

    def test_speech_above_the_threshold_keeps_the_window_open(self):
        self.app.set_wake(True)
        self.app._listen_until = time.monotonic() + 1
        self.app.events.put(("level", self.app._voice_threshold + 100))
        self.app.pump()
        self.assertGreater(self.app._listen_until, time.monotonic() + gui.LISTEN_SECONDS - 1)

    def test_explicit_prefix_is_stripped_so_the_request_runs(self):
        handled: list[str] = []
        self.app._handle = handled.append
        self.app.handle("system command next", explicit=True)
        self.app.handle("play system command", explicit=True)   # title, not catchphrase
        self.app.handle("hey spotify next", explicit=True)
        self.app.handle("play hey spotify", explicit=True)      # title, not catchphrase
        self.assertEqual(handled, ["next", "play system command", "next",
                                   "play hey spotify"])

    def test_listener_ready_arms_voice_activation(self):
        class FakeProc:
            stdout = ["READY\n"]
        self.app.read_listener(FakeProc())
        self.assertTrue(self.app._mic_ready)
        self.assertEqual(self.controls, ["arm"])

    def test_listener_ready_refreshes_an_open_hands_free_window(self):
        self.app.set_wake(True)
        self.app._listen_until = time.monotonic() + 1
        self.controls.clear()

        class FakeProc:
            stdout = ["READY\n"]

        self.app.read_listener(FakeProc())
        self.assertTrue(self.app._wake, "a listener restart must not close the loop")
        self.assertEqual(self.controls, ["levels"])
        self.assertGreater(self.app._listen_until,
                           time.monotonic() + gui.LISTEN_SECONDS - 1,
                           "the restarted listener gets a fresh full window")

    def test_listener_ready_stays_push_to_talk_when_mic_is_off(self):
        class FakeProc:
            stdout = ["READY\n"]
        self.app.toggle_mic()                # voice activation off
        self.controls.clear()
        self.app.read_listener(FakeProc())
        self.assertEqual(self.controls, [])

    def test_typed_activation_phrase_turns_listening_back_on(self):
        self.app.toggle_mic()                       # Mic off: voice activation off
        self.assertFalse(self.app._voice_on)
        self.controls.clear()
        self.app.handle("system command", explicit=True)
        self.root.update(); self.app.pump(); self.root.update()
        self.assertTrue(self.app._voice_on)
        self.assertTrue(self.app._wake)
        self.assertEqual(self.controls, ["arm", "levels"])

    def test_stop_listening_turns_voice_activation_off(self):
        self.app.set_wake(True)
        self.app.handle("stop listening")
        self.root.update(); self.app.pump(); self.root.update()
        self.assertFalse(self.app._voice_on)
        self.assertFalse(self.app._wake)
        self.assertEqual(self.controls[-1], "idle")

    def test_stop_and_pause_pause_the_song_and_never_touch_the_mic(self):
        """`pause` and `stop` both pause the song; only `stop listening` mutes the mic."""
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (
            calls.append((method, path)) or {})
        try:
            # pause is music only: it must leave the mic exactly as it was
            self.app.handle("pause", explicit=True)
            self.root.update(); self.app.pump(); self.root.update()
            self.assertIn(("PUT", "/me/player/pause"), calls)
            self.assertTrue(self.app._voice_on, "pause must not touch the mic")
            self.assertEqual(self.controls, [], "pause must not touch the mic")
            # stop pauses the song too - it must NOT stop listening
            calls.clear()
            self.app.set_wake(True)              # hands-free window open
            self.controls.clear()
            self.app.handle("stop")
            self.root.update(); self.app.pump(); self.root.update()
            self.assertIn(("PUT", "/me/player/pause"), calls,
                          "stop pauses the song like pause")
            self.assertTrue(self.app._voice_on, "stop must not turn voice activation off")
            self.assertTrue(self.app._wake, "stop must not close the listening window")
            self.assertEqual(self.controls, [], "stop must not touch the mic")
            # ...and the same from a push-to-talk clip
            calls.clear()
            self.app.set_wake(False)
            self.app.handle("stop", explicit=True)
            self.root.update(); self.app.pump(); self.root.update()
            self.assertIn(("PUT", "/me/player/pause"), calls)
            self.assertTrue(self.app._voice_on)
            # skip is next: it asks Spotify for its own next track
            calls.clear()
            self.app._playing = True
            seen: list[str] = []
            self.app.playback = seen.append          # don't touch Spotify in a test
            self.app.handle("skip", explicit=True)
            self.root.update(); self.app.pump(); self.root.update()
            self.assertEqual(seen, ["next"], "'skip' runs the same next as the next button")
        finally:
            self.app.session.request = original

    def test_mic_button_toggles_voice_activation(self):
        """Mic turns voice activation (listening for "system command") off and on."""
        self.assertTrue(self.app._voice_on)           # on by default
        self.assertNotEqual(self.app.mic_btn.cget("bg"), gui.button_face())   # lit
        self.assertEqual(self.app.mic_btn.cget("fg"), gui.ACCENT2)
        self.app.toggle_mic()
        self.assertFalse(self.app._voice_on)
        self.assertEqual(self.app.mic_btn.cget("bg"), gui.button_face())   # quiet
        self.assertEqual(self.app.mic_btn.cget("fg"), gui.WARN)
        self.app.toggle_mic()
        self.assertTrue(self.app._voice_on)
        self.assertEqual(self.controls, ["idle", "arm"])

    def test_mic_off_closes_an_open_input_window(self):
        self.app.set_wake(True)
        self.app.toggle_mic()                 # Mic off
        self.assertFalse(self.app._voice_on)
        self.assertFalse(self.app._wake)
        self.assertEqual(self.controls, ["levels", "quiet", "idle"])

    def test_prev_uses_spotifys_own_previous_and_keeps_the_queue(self):
        # Spotify's own `previous` keeps the play context (playlist / radio /
        # autoplay) and the hand-queued songs intact; the Curator never replaces
        # the context just to step back.
        calls: list[tuple] = []
        state = {"item": {"uri": "spotify:track:new"}, "progress_ms": 1000,
                 "is_playing": True}

        def request(method, path, **kw):
            calls.append((method, path, kw))
            if method == "POST" and path == "/me/player/previous":
                state.update(item={"uri": "spotify:track:old"}, progress_ms=0)
            if method == "GET" and path == "/me/player":
                return dict(state)
            return {}

        original = self.app.session.request
        self.app.session.request = request
        try:
            self.app._track_history = [("spotify:track:old", "Old"),
                                       ("spotify:track:new", "New")]
            self.app._track_state = {"uri": "spotify:track:new"}
            self.app.playback("prev")
            for _ in range(30):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        mutations = [(m, p) for m, p, _k in calls if m != "GET"]
        self.assertEqual(mutations, [("POST", "/me/player/previous")])
        self.assertIn("Previous track", self.app.feed[-1][0])
        self.assertTrue(self.app.feed[-1][0].rstrip().endswith(gui.sc.CONFIRMED_MARK),
                        "the read-back confirmed the skip")

    def test_prev_falls_back_to_the_remembered_song_when_refused(self):
        # Spotify's previous is refused (start of a context): only then does the
        # app replay the song it saw playing a moment ago, by URI.
        calls: list[tuple] = []

        playing = {"on": False}

        def request(method, path, **kw):
            calls.append((method, path, kw))
            if method == "POST" and path == "/me/player/previous":
                raise gui.sc.SpotifyError("Restriction violated", status=403)
            if method == "PUT" and path == "/me/player/play":
                playing["on"] = True
            if method == "GET" and path == "/me/player":
                return {"is_playing": playing["on"],
                        "item": {"uri": "spotify:track:old"}}
            return {}

        original = self.app.session.request
        self.app.session.request = request
        try:
            self.app._track_history = [("spotify:track:old", "Old"),
                                       ("spotify:track:new", "New")]
            self.app._track_state = {"uri": "spotify:track:new"}
            self.app.playback("prev")
            for _ in range(30):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertIn(("PUT", "/me/player/play"), [(m, p) for m, p, _k in calls])
        play = next(kw for m, p, kw in calls if (m, p) == ("PUT", "/me/player/play"))
        self.assertEqual(play["body"], {"uris": ["spotify:track:old"]})
        self.assertIn("earlier song", self.app.feed[-1][0])

    def test_replay_uses_spotifys_own_previous_then_seeks_to_the_start(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._track_history = [("spotify:track:old", "Old Song"),
                                       ("spotify:track:new", "New Song")]
            self.app._track_state = {"uri": "spotify:track:new"}
            self.app.playback("replay")
            for _ in range(20):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        mutations = [(m, p, kw) for m, p, kw in calls if m != "GET"]
        self.assertEqual([(m, p) for m, p, _kw in mutations],
                         [("POST", "/me/player/previous"),
                          ("PUT", "/me/player/seek")])
        self.assertEqual(mutations[1][2]["params"], {"position_ms": 0})
        self.assertIn("Replaying Old Song", self.app.feed[-1][0])

    def test_replay_falls_back_to_the_remembered_song_when_refused(self):
        calls: list[tuple] = []

        playing = {"on": False}

        def request(method, path, **kw):
            calls.append((method, path, kw))
            if method == "POST" and path == "/me/player/previous":
                raise gui.sc.SpotifyError("Restriction violated", status=403)
            if method == "PUT" and path == "/me/player/play":
                playing["on"] = True
            if method == "GET" and path == "/me/player":
                return {"is_playing": playing["on"],
                        "item": {"uri": "spotify:track:old"}}
            return {}

        original = self.app.session.request
        self.app.session.request = request
        try:
            self.app._track_history = [("spotify:track:old", "Old Song"),
                                       ("spotify:track:new", "New Song")]
            self.app._track_state = {"uri": "spotify:track:new"}
            self.app.playback("replay")
            for _ in range(30):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertIn(("PUT", "/me/player/play"), [(m, p) for m, p, _k in calls])
        play = next(kw for m, p, kw in calls if (m, p) == ("PUT", "/me/player/play"))
        self.assertEqual(play["body"], {"uris": ["spotify:track:old"]})
        self.assertIn("Replaying Old Song", self.app.feed[-1][0])

    def test_replay_with_no_history_restarts_the_current_song(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._track_history = []
            self.app._track_state = {"uri": "spotify:track:new"}
            self.app.playback("replay")
            for _ in range(20):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertEqual(calls[0][1], "/me/player/seek")
        self.assertEqual(calls[0][2]["params"], {"position_ms": 0})
        self.assertIn("from the start", self.app.feed[-1][0])

    def test_play_and_pause_answer_locally_when_already_there(self):
        calls: list[str] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append(path) or {})
        try:
            self.app._playing = True
            self.app.playback("play")
            self.app.pump()
            self.app._playing = False
            self.app.playback("pause")
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertEqual(calls, [])                 # no pointless API calls
        self.assertIn("Already paused", self.app.feed[-1][0])

    def test_partial_track_state_cannot_crash_the_update_path(self):
        # a half-filled state (no duration/progress) used to raise KeyError inside
        # update_now, and that also killed the event pump for the rest of the session
        self.app._track_state = {"uri": "spotify:track:old"}
        self.app.update_now({"title": "New", "artists": "A", "total": 1000,
                             "progress": 100, "playing": True,
                             "uri": "spotify:track:new", "art": None})
        self.assertEqual(self.app.track.cget("text"), "New")

    def test_every_refusal_has_a_human_message(self):
        class Refused(Exception):
            status = 403

        for action in gui.CuratorApp.RESTRICTION_MESSAGES:
            message = self.app.friendly_error(action, Refused("...Restriction violated..."))
            self.assertNotIn("Restriction", message, action)
            self.assertGreater(len(message), 20, action)
        class Missing(Exception):
            status = 404
        self.assertIn("no active device", self.app.friendly_error("play", Missing("x")))

    def test_undo_restores_the_earlier_song_with_spotifys_own_previous(self):
        # A track change records the song that was playing; undo first asks
        # Spotify's own `previous` so the queue and context stay intact.
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._push_undo("track", uri="spotify:track:old")
            message = self.app.undo_last_action()
        finally:
            self.app.session.request = original
        self.assertEqual([(m, p) for m, p, _k in calls],
                         [("POST", "/me/player/previous")])
        self.assertNotIn(("PUT", "/me/player/play"), [(m, p) for m, p, _k in calls])
        self.assertIn("earlier song", message)

    def test_undo_falls_back_to_the_song_by_uri_when_previous_is_refused(self):
        # Spotify refuses `previous` at the start of a context; only then does
        # undo play the remembered song directly by URI.
        calls: list[tuple] = []

        def request(method, path, **kw):
            calls.append((method, path, kw))
            if method == "POST" and path == "/me/player/previous":
                raise gui.sc.SpotifyError("Restriction violated", status=403)
            return {}

        original = self.app.session.request
        self.app.session.request = request
        try:
            self.app._push_undo("track", uri="spotify:track:old")
            message = self.app.undo_last_action()
        finally:
            self.app.session.request = original
        self.assertIn(("PUT", "/me/player/play"), [(m, p) for m, p, _k in calls])
        play = next(kw for m, p, kw in calls if (m, p) == ("PUT", "/me/player/play"))
        self.assertEqual(play["body"], {"uris": ["spotify:track:old"]})
        self.assertIn("earlier song", message)

    def test_undo_remembers_only_the_last_three_actions(self):
        for volume in (10, 20, 30, 40):
            self.app._push_undo("volume", volume=volume)
        self.assertEqual([e["volume"] for e in self.app._undo], [20, 30, 40])

    def test_undo_walks_back_three_actions_then_reports_nothing_left(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            for volume in (20, 35, 50):
                self.app._push_undo("volume", volume=volume)
            messages = [self.app.undo_last_action() for _ in range(3)]
            with self.assertRaises(gui.sc.PlanError):
                self.app.undo_last_action()          # 4th: nothing left
        finally:
            self.app.session.request = original
        volumes = [kw["params"]["volume_percent"] for _m, p, kw in calls
                   if p == "/me/player/volume"]
        self.assertEqual(volumes, [50, 35, 20])      # newest first
        self.assertTrue(all("volume" in m for m in messages))

    def test_undo_puts_back_the_old_position_repeat_and_volume(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._push_undo("volume", volume=40)
            self.app._push_undo("repeat", repeat="off")
            self.app._push_undo("seek", pos=65000)
            self.app.undo_last_action()
            self.app.undo_last_action()
            self.app.undo_last_action()
        finally:
            self.app.session.request = original
        puts = [(method, path, kw["params"]) for method, path, kw in calls
                if method == "PUT"]            # the read-backs are GETs
        self.assertEqual(puts, [
            ("PUT", "/me/player/seek", {"position_ms": 65000}),
            ("PUT", "/me/player/repeat", {"state": "off"}),
            ("PUT", "/me/player/volume", {"volume_percent": 40}),
        ])

    def test_undo_of_a_queued_song_skips_it_the_moment_it_starts(self):
        calls: list[tuple] = []
        original = self.app.session.request

        def fake(method, path, **kw):
            calls.append((method, path, kw))
            if path == "/me/player":
                return {"item": {"uri": "spotify:track:now"}}
            if path == "/me/player/queue":
                return {"queue": [{"uri": "spotify:track:later"}]}
            return {}

        self.app.session.request = fake
        try:
            self.app._push_undo("queue", uris=["spotify:track:later"], label="Later - B")
            message = self.app.undo_last_action()
        finally:
            self.app.session.request = original
        self.assertIn("Later - B", message)
        self.assertIn("skipped when it starts", message)
        self.assertIn("spotify:track:later", self.app._cancel_on_play)
        self.assertFalse(any(p == "/me/player/play" for _m, p, _k in calls),
                         "undo of a queue must never jump to the earlier song")

    def test_undo_of_a_queued_song_already_playing_skips_it_now(self):
        calls: list[tuple] = []
        original = self.app.session.request

        def fake(method, path, **kw):
            calls.append((method, path, kw))
            if path == "/me/player":
                return {"item": {"uri": "spotify:track:later"}}
            return {}

        self.app.session.request = fake
        try:
            self.app._push_undo("queue", uris=["spotify:track:later"], label="Later - B")
            message = self.app.undo_last_action()
        finally:
            self.app.session.request = original
        self.assertIn("skipped", message)
        self.assertIn(("POST", "/me/player/next"), [(m, p) for m, p, _k in calls])
        self.assertIn("spotify:track:later", self.app._skip_guard)

    def test_undo_of_a_queue_that_already_played_reports_nothing_to_unqueue(self):
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (
            {"item": {"uri": "spotify:track:other"}} if path == "/me/player"
            else {"queue": []})
        try:
            self.app._push_undo("queue", uris=["spotify:track:gone"], label="Gone")
            with self.assertRaises(gui.sc.PlanError):
                self.app.undo_last_action()
        finally:
            self.app.session.request = original

    def test_a_cancelled_queue_song_is_auto_skipped_without_logging_a_user_skip(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        logged: list = []
        old_log = gui.sc.log_skip
        gui.sc.log_skip = logged.append
        try:
            self.app._cancel_on_play.add("spotify:track:later")
            self.app.update_now({"title": "Now", "artists": "A", "total": 200000,
                                 "progress": 195000, "playing": True,
                                 "uri": "spotify:track:now", "art": None})
            self.app.update_now({"title": "Later", "artists": "B", "total": 200000,
                                 "progress": 0, "playing": True,
                                 "uri": "spotify:track:later", "art": None})
            for _ in range(50):
                if any(p == "/me/player/next" for _m, p, _k in calls):
                    break
                time.sleep(0.02)
            self.assertIn(("POST", "/me/player/next"), [(m, p) for m, p, _k in calls])
            self.assertNotIn("spotify:track:later", self.app._cancel_on_play)
            # leaving the cancelled track is not a user skip
            self.app.update_now({"title": "After", "artists": "C", "total": 200000,
                                 "progress": 0, "playing": True,
                                 "uri": "spotify:track:after", "art": None})
            self.assertEqual(logged, [])
            # a genuine early skip is still logged
            self.app.update_now({"title": "Third", "artists": "D", "total": 200000,
                                 "progress": 0, "playing": True,
                                 "uri": "spotify:track:third", "art": None})
            self.assertEqual([row["uri"] for row in logged], ["spotify:track:after"])
        finally:
            self.app.session.request = original
            gui.sc.log_skip = old_log
            self.app._cancel_on_play.clear()
            self.app._skip_guard.clear()

    def test_a_command_records_an_undo_entry_before_it_runs(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._playing = False
            self.app._progress_ms = 5000
            self.app._track_state = {"uri": "spotify:track:now"}
            self.app._handle("skip ahead 30")
        finally:
            self.app.session.request = original
        self.assertEqual(self.app._undo[-1], {"kind": "seek", "pos": 5000})
        self.assertIn(("PUT", "/me/player/seek"), [(m, p) for m, p, _k in calls])

    def test_next_with_nothing_next_reports_it_and_changes_nothing(self):
        # Spotify answers some skips with 200 yet stays on the track. The app
        # re-reads /me/player once and says so - it never starts a context or
        # picks what plays next, so the queue and autoplay stay Spotify's.
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (
            calls.append((method, path, kw))
            or {"item": {"uri": "spotify:track:x"}})
        try:
            self.app._explain_no_change("next", "spotify:track:x", {"ok": True})
            for _ in range(20):
                self.root.update(); time.sleep(0.02)
            self.app.pump()                   # feed rows arrive through the event pump
        finally:
            self.app.session.request = original
        self.assertEqual([(m, p) for m, p, _k in calls if m != "GET"], [])
        self.assertEqual(calls[0][:2], ("GET", "/me/player"))
        self.assertEqual(self.app.feed[-1][0].strip(),
                         "Nothing next - Spotify's queue ends here")

    def test_no_change_check_stays_quiet_when_the_skip_did_move(self):
        # a slow poll used to make a working skip look stuck (and that false
        # positive is what started replacing Spotify's play context)
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (
            calls.append((method, path, kw))
            or {"item": {"uri": "spotify:track:y"}})
        try:
            self.app._explain_no_change("next", "spotify:track:x", {"ok": True})
            for _ in range(20):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertEqual([(m, p) for m, p, _k in calls if m != "GET"], [])
        self.assertEqual(calls[0][:2], ("GET", "/me/player"))
        self.assertEqual(self.app.feed, [])

    def test_no_change_check_does_nothing_when_the_skip_failed(self):
        calls: list[tuple] = []
        original = self.app.session.request
        self.app.session.request = lambda method, path, **kw: (calls.append((method, path, kw)) or {})
        try:
            self.app._explain_no_change("next", "spotify:track:x", {"ok": False})
            for _ in range(5):
                self.root.update(); time.sleep(0.02)
            self.app.pump()
        finally:
            self.app.session.request = original
        self.assertEqual(calls, [])            # no extra call; the error row is already shown
        self.assertEqual(self.app.feed, [])

    def test_restriction_errors_are_explained(self):
        class Refused(Exception):
            status = 403

        message = self.app.friendly_error("prev", Refused("...Restriction violated..."))
        self.assertIn("start of the playlist", message)
        message = self.app.friendly_error("next", Refused("...Restriction violated..."))
        self.assertIn("nothing after this track", message)

    def test_queue_position_reaches_the_caption(self):
        self.app.update_next({"title": "One", "artists": "B", "art": None,
                              "position": 1, "total": 2})
        self.assertEqual(self.app.next_caption.cget("text"), "Up Next... [1/2]")
        self.app.update_next({"title": "", "artists": "", "art": None, "total": 0})
        self.assertEqual(self.app.next_caption.cget("text"), "Up Next...")

    def test_poller_reports_how_many_are_queued(self):
        # poll_player turns /me/player/queue into the caption's [1/N]
        state = {"item": {"name": "Now", "uri": "spotify:track:now", "duration_ms": 1000,
                          "artists": [{"name": "A"}], "album": {"images": []}},
                 "progress_ms": 10, "is_playing": True}
        queued = {"queue": [{"name": "One", "artists": [{"name": "B"}],
                              "album": {"images": []}},
                             {"name": "Two", "artists": [{"name": "C"}],
                              "album": {"images": []}}]}

        self.app.session.request = lambda method, path, **kw: (
            state if path == "/me/player" else queued)
        self.app._queue_at = 0.0         # force the throttled queue fetch to run
        self.app._queue_track = None
        self.app.poll_player(once=True)

        payloads = []
        while True:
            try:
                kind, value = self.app.events.get_nowait()
            except queue.Empty:
                break
            if kind == "next":
                payloads.append(value)
        # the background poller may also land a 'next' event - find ours by its size
        self.assertIn((1, 2), [(p["position"], p["total"]) for p in payloads])
        self.assertEqual(next(p for p in payloads if p["total"] == 2)["title"], "One")

    def test_hotwords_are_built_without_crashing(self):
        self.assertIsInstance(self.app._hotwords(), str)

    def test_undo_memory_starts_empty(self):
        self.assertEqual(self.app._undo, [])

    def test_debug_button_sits_before_log_and_toggles_the_live_log(self):
        debug_frame, log_frame = self.app.debug_btn.master, self.app.log_btn.master
        slaves = debug_frame.master.pack_slaves()
        self.assertEqual(slaves.index(log_frame) - 1, slaves.index(debug_frame),
                         "the Debug button must sit right before Log")
        resting = self.app.debug_btn.cget("bg")
        old_log, gui.DEBUG_LOG = gui.DEBUG_LOG, None
        with tempfile.TemporaryDirectory() as folder:
            gui.DEBUG_LOG = Path(folder) / "debug.log"
            try:
                self.assertFalse(self.app._debug_on)
                self.app.toggle_debug()                 # click Debug: on
                self.root.update()
                self.assertTrue(self.app._debug_on)
                self.assertIsNotNone(self.app._debug_win)
                self.assertTrue(self.app._debug_win.winfo_exists())
                self.assertNotEqual(self.app.debug_btn.cget("bg"), resting,
                                    "Debug must be lit while it is recording")
                self.app.debug("hello from the test")
                self.app.pump()
                self.assertIn("hello from the test",
                              self.app._debug_text.get("1.0", "end"))
                self.assertIn("hello from the test",
                              gui.DEBUG_LOG.read_text(encoding="utf-8"))
                self.app.toggle_debug()                 # click Debug again: off
                self.root.update()
                self.assertFalse(self.app._debug_on)
                self.assertIsNone(self.app._debug_win)
                self.assertEqual(self.app.debug_btn.cget("bg"), resting)
                self.app.debug("while off")
                self.assertNotIn("while off", gui.DEBUG_LOG.read_text(encoding="utf-8"))
            finally:
                if self.app._debug_on:
                    self.app.stop_debug()       # while DEBUG_LOG still points at the temp file
                gui.DEBUG_LOG = old_log

    def test_debug_on_startup_setting_opens_the_log_at_launch(self):
        old_log = gui.DEBUG_LOG
        with tempfile.TemporaryDirectory() as folder:
            gui.DEBUG_LOG = Path(folder) / "debug.log"
            try:
                self.app.session.config["debug_on_startup"] = True
                self.app._debug_on_startup()        # what __init__ schedules at launch
                self.root.update()
                self.assertTrue(self.app._debug_on)
                self.assertIsNotNone(self.app._debug_win)
                self.assertTrue(self.app._debug_win.winfo_exists())
            finally:
                self.app.stop_debug()           # while DEBUG_LOG still points at the temp file
                gui.DEBUG_LOG = old_log

    def _apply_settings_panel(self) -> None:
        """Open Settings, wait for it to appear, press Apply."""
        self.app.open_settings()
        win = self.app.settings_win
        deadline = time.time() + 1.0
        while time.time() < deadline and not win.winfo_ismapped():
            self.root.update()
            time.sleep(0.01)
        apply_btn = next((w for w in self._widgets(win)
                          if isinstance(w, tk.Button) and w.cget("text") == "Apply"), None)
        self.assertIsNotNone(apply_btn)
        apply_btn.invoke()
        self.root.update()

    @staticmethod
    def _audio_config(**overrides) -> dict:
        config = {"client_id": "test", "mic_device": 0, "voice_threshold": 900,
                  "voice_silence_ms": 450, "voice_min_speech_ms": 150,
                  "voice_buffer_seconds": 8,
                  "local_stt": {"enabled": True, "model": "tiny.en"}}
        config.update(overrides)
        return config

    def test_apply_updates_live_config_without_restarting_for_non_mic_changes(self):
        # The 3:38 PM regression: saving Settings restarted a healthy listener
        # in the middle of an open listening loop and dropped the user's command.
        saved: dict = {}
        old_load, old_save = gui.sc.load_config, gui.sc.save_config
        gui.sc.load_config = self._audio_config
        gui.sc.save_config = lambda data: saved.update(data)
        self.app._start_numpad_watch = lambda: None
        self.app.session.config = self._audio_config()
        restarted: list[bool] = []
        self.app.restart_listener = lambda: restarted.append(True)
        try:
            self._apply_settings_panel()
            self.assertEqual(restarted, [],
                             "unchanged mic/recognition settings must leave the listener alone")
            self.assertEqual(self.app.session.config.get("local_stt", {}).get("model"),
                             "tiny.en")
            self.assertIn("mic_device", self.app.session.config)
            self.assertIn("voice_threshold", self.app.session.config)
            self.assertIn("mic kept running", self.app.feed[-1][0])
        finally:
            gui.sc.load_config, gui.sc.save_config = old_load, old_save

    def test_apply_restarts_listener_when_mic_or_model_setting_changes(self):
        saved: dict = {}
        old_load, old_save = gui.sc.load_config, gui.sc.save_config
        gui.sc.load_config = self._audio_config
        gui.sc.save_config = lambda data: saved.update(data)
        self.app._start_numpad_watch = lambda: None
        old = self._audio_config()
        old["local_stt"] = {"enabled": True, "model": "small.en"}
        self.app.session.config = old
        restarted: list[bool] = []
        self.app.restart_listener = lambda: restarted.append(True)
        try:
            self._apply_settings_panel()
            self.assertEqual(restarted, [True],
                             "a new whisper model must restart the listener")
            self.assertIn("mic restarted", self.app.feed[-1][0])
        finally:
            gui.sc.load_config, gui.sc.save_config = old_load, old_save

    def test_title_fitting_is_skipped_when_nothing_changed(self):
        fits: list[bool] = []
        self.app._fit_soon = lambda: fits.append(True)
        now = {"title": "Same Song", "artists": "Same Artist", "total": 1000,
               "progress": 0, "playing": True, "uri": "spotify:track:same", "art": None}
        self.app.update_now(now)
        self.app.update_now(dict(now, progress=500))        # poll with no text change
        self.assertEqual(len(fits), 1, "only the first update changed the text")
        self.app.update_now(dict(now, title="Other Song"))
        self.assertEqual(len(fits), 2)
        nxt = {"title": "Next Song", "artists": "Next Artist", "art": None, "total": 2}
        self.app.update_next(nxt)
        self.app.update_next(dict(nxt))                     # same queue, no text change
        self.assertEqual(len(fits), 3)
        self.app.update_next(dict(nxt, title="Another Next"))
        self.assertEqual(len(fits), 4)

    def test_ring_redraws_are_quantised(self):
        self.app.listening = True
        self.app._dot_peak = 1000
        self.app._draw_dot(500)
        first = self.app._dot_key
        self.app._draw_dot(505)          # tiny change lands on the same step: no redraw
        self.assertEqual(self.app._dot_key, first)
        self.app._draw_dot(900)          # large change moves to a new step
        self.assertNotEqual(self.app._dot_key, first)

    def test_mic_ring_is_always_painted_including_after_a_rebuild(self):
        # painted from the first frame - no sound has arrived in a test app
        self.assertTrue(self.app.dot.find_all(), "ring must show before any voice")
        self.app.listening = True
        self.app._draw_dot(0)                       # idle ring cached
        self.app.rebuild()                          # what Appearance > Apply runs
        self.root.update_idletasks()
        self.assertTrue(self.app.dot.find_all(),
                        "a rebuild must repaint the idle ring, not leave it blank")
        self.app._draw_dot(0)                       # and the cache still coalesces
        self.assertEqual(self.app._dot_key, (0.0, True))

    def test_gui_log_is_rotated_once_it_gets_too_big(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gui.log"
            path.write_text("x" * 200, encoding="utf-8")
            gui._cap_log(path, limit=100)
            self.assertFalse(path.exists(), "a log past the cap is wiped on launch")
            path.write_text("y" * 50, encoding="utf-8")
            gui._cap_log(path, limit=100)
            self.assertTrue(path.exists(), "a small log is kept")
            self.assertEqual(path.read_text(encoding="utf-8"), "y" * 50)

    def test_paused_progress_tick_does_not_repaint_the_bar(self):
        draws: list[bool] = []
        original = self.app._show_progress
        self.app._show_progress = lambda: draws.append(True)
        try:
            self.app._playing = False
            self.app._tick_progress()
            self.assertEqual(draws, [], "a paused track cannot move: no repaint")
            self.app._playing = True
            self.app._tick_progress()
            self.assertEqual(draws, [True])
        finally:
            self.app._show_progress = original

    def test_song_length_label_fits_inside_the_progress_bar(self):
        # 3:24 at the far right: the old centre anchor ran its text box to y=23
        # in a 20 px canvas with the last column on the edge, so the digits were
        # shaved at the bottom and right.
        self.app._total_ms = 204000
        self.app._progress_ms = 100000
        self.app._playing = True
        self.root.update()
        self.app._draw_progress()
        self.root.update_idletasks()
        bar = self.app.progress
        labels = [i for i in bar.find_all()
                  if bar.type(i) == "text" and bar.itemcget(i, "text") == "3:24"]
        self.assertEqual(len(labels), 1)
        x0, y0, x1, y1 = bar.bbox(labels[0])
        self.assertGreaterEqual(x0, 0)
        self.assertGreaterEqual(y0, 0)
        self.assertLessEqual(x1, bar.winfo_width() - 1,
                             "the length must not touch the right edge")
        self.assertLessEqual(y1, bar.winfo_height(),
                             "the length must not be clipped at the bottom")

    def test_queue_is_read_less_often_while_paused(self):
        state = {"item": {"name": "Now", "uri": "spotify:track:now", "id": "now",
                          "duration_ms": 1000, "artists": [{"name": "A"}],
                          "album": {"images": []}},
                 "progress_ms": 10, "is_playing": False}
        calls: list[str] = []

        def fake(method, path, **kw):
            calls.append(path)
            return state if path == "/me/player" else {"queue": []}

        self.app.session.request = fake
        self.app._playing = False
        self.app._queue_track = "now"
        self.app._queue_dirty = 0.0
        self.app._queue_at = time.monotonic() - 20     # stale while playing, fresh paused
        self.app.poll_player(once=True)
        self.assertEqual(calls.count("/me/player/queue"), 0, "no queue read while paused")
        self.app._playing = True
        self.app._queue_at = time.monotonic() - 20
        self.app.poll_player(once=True)
        self.assertEqual(calls.count("/me/player/queue"), 1, "playing reads it every 10 s")

    def test_polling_is_fast_after_activity_and_slow_when_settled(self):
        self.app._playing = True
        self.app._fast_until = time.monotonic() + gui.POLL_FAST_WINDOW   # just launched
        self.assertEqual(self.app.poll_interval(), gui.POLL_PLAYING)
        self.app._fast_until = time.monotonic() - 1      # nothing happened for a while
        self.assertEqual(self.app.poll_interval(), gui.POLL_SLOW)
        self.app.refresh_now(queue=False)                # a command wakes the poller...
        self.assertEqual(self.app.poll_interval(), gui.POLL_PLAYING)
        self.app._fast_until = time.monotonic() - 1
        self.app.update_now({"title": "New Song", "artists": "X", "total": 1000,
                             "progress": 0, "playing": True, "uri": "spotify:track:new",
                             "art": None})
        self.assertEqual(self.app.poll_interval(), gui.POLL_PLAYING,
                         "a track change opens a fresh fast window")
        self.assertGreater(gui.POLL_SLOW, gui.POLL_PLAYING)

    def test_polling_backs_off_when_paused_or_nothing_is_playing(self):
        self.app._hidden = False
        self.app._fast_until = time.monotonic() - 1
        self.app._playing = True
        self.assertEqual(self.app.poll_interval(), gui.POLL_SLOW)
        self.app._playing = False
        self.assertEqual(self.app.poll_interval(), gui.POLL_IDLE,
                         "a paused or empty player has nothing to keep fresh")
        self.app.refresh_now(queue=False)               # activity still goes fast
        self.assertEqual(self.app.poll_interval(), gui.POLL_PAUSED)
        self.assertGreater(gui.POLL_IDLE, gui.POLL_SLOW)

    def test_hidden_window_polls_slowly_and_skips_the_queue(self):
        state = {"item": {"name": "Now", "uri": "spotify:track:now", "id": "now",
                          "duration_ms": 1000, "artists": [{"name": "A"}],
                          "album": {"images": []}},
                 "progress_ms": 10, "is_playing": True}
        calls: list[str] = []
        old_request = self.app.session.request
        old_hidden = self.app._hidden
        old_fast = self.app._fast_until
        try:
            self.app.session.request = lambda method, path, **kw: (
                calls.append(path) or (state if path == "/me/player" else {"queue": []}))
            self.app._hidden = True
            self.app._fast_until = time.monotonic() + gui.POLL_FAST_WINDOW
            self.app._playing = True
            self.assertEqual(self.app.poll_interval(), gui.POLL_HIDDEN_PLAYING,
                             "a hidden card does not pay for the fast window")
            self.app._playing = False
            self.assertEqual(self.app.poll_interval(), gui.POLL_HIDDEN_PAUSED)
            self.app._playing = True
            self.app._queue_at = 0.0
            self.app._queue_track = None
            self.app.poll_player(once=True)
            self.assertEqual(calls.count("/me/player/queue"), 0,
                             "no queue read while nothing can see it")
        finally:
            self.app.session.request = old_request
            self.app._hidden = old_hidden
            self.app._fast_until = old_fast

    def test_nothing_playing_skips_queue_reads(self):
        state = {"item": None, "progress_ms": 0, "is_playing": False}
        calls: list[str] = []
        old_request = self.app.session.request
        old_hidden = self.app._hidden
        old_at, old_track = self.app._queue_at, self.app._queue_track
        try:
            self.app.session.request = lambda method, path, **kw: (
                calls.append(path) or (state if path == "/me/player" else {"queue": []}))
            self.app._hidden = False
            self.app._queue_at = 0.0
            self.app._queue_track = "old"
            self.app.poll_player(once=True)
            self.assertEqual(calls.count("/me/player/queue"), 0,
                             "no queue read when no track is playing")
            self.assertIsNone(self.app._queue_track)
        finally:
            self.app.session.request = old_request
            self.app._hidden = old_hidden
            self.app._queue_at, self.app._queue_track = old_at, old_track

    def test_restoring_the_window_from_minimised_refreshes_at_once(self):
        old_state = self.app.root.state
        old_fast = self.app._fast_until
        old_hidden = self.app._hidden
        try:
            self.app._hidden = False
            self.app._fast_until = time.monotonic() - 1
            self.app.root.state = lambda: "iconic"
            self.app._sync_visibility()
            self.assertTrue(self.app._hidden)
            self.assertLess(self.app._fast_until, time.monotonic(),
                            "minimising does not open a fast window")
            self.app.root.state = lambda: "normal"
            self.app._poll_now.clear()
            self.app._queue_at = time.monotonic()
            self.app._sync_visibility()
            self.assertFalse(self.app._hidden)
            self.assertTrue(self.app._poll_now.is_set(), "restoring wakes the poller")
            self.assertGreater(self.app._fast_until, time.monotonic())
            self.assertEqual(self.app._queue_at, 0.0, "and re-reads the queue")
        finally:
            self.app.root.state = old_state
            self.app._hidden = old_hidden
            self.app._fast_until = old_fast

    def test_debug_on_startup_setting_is_saved_by_apply(self):
        saved: dict = {}
        old_load, old_save = gui.sc.load_config, gui.sc.save_config
        gui.sc.load_config = lambda: {"client_id": "test", "debug_on_startup": False}
        gui.sc.save_config = lambda data: saved.update(data)
        self.app._start_numpad_watch = lambda: None
        try:
            self.app.open_settings()
            win = self.app.settings_win
            deadline = time.time() + 1.0
            while time.time() < deadline and not win.winfo_ismapped():
                self.root.update()
                time.sleep(0.01)
            box = apply_btn = None
            stack = [win]
            while stack:
                widget = stack.pop()
                if isinstance(widget, tk.Checkbutton) and "Debug log" in widget.cget("text"):
                    box = widget
                if isinstance(widget, tk.Button) and widget.cget("text") == "Apply":
                    apply_btn = widget
                stack.extend(widget.winfo_children())
            self.assertIsNotNone(box, "Settings has no Debug on Startup checkbox")
            self.assertIsNotNone(getattr(box, "_tooltip", None),
                                 "the checkbox has no hover tooltip")
            self.assertIsNotNone(apply_btn)
            box.invoke()                            # tick the box
            self.root.update()
            apply_btn.invoke()                      # Apply
            self.root.update()
            self.assertTrue(saved.get("debug_on_startup"))
            self.assertTrue(self.app.session.config.get("debug_on_startup"),
                            "Apply must update the live session config, not only disk")
        finally:
            gui.sc.load_config, gui.sc.save_config = old_load, old_save

    # ------------------------------------------------- headless / tray / update
    def _settings_checkboxes(self) -> dict:
        """Open Settings and return its Checkbuttons keyed by their text."""
        self.app.open_settings()
        win = self.app.settings_win
        deadline = time.time() + 1.0
        while time.time() < deadline and not win.winfo_ismapped():
            self.root.update()
            time.sleep(0.01)
        boxes = {}
        stack = [win]
        while stack:
            widget = stack.pop()
            if isinstance(widget, tk.Checkbutton):
                boxes[widget.cget("text")] = widget
            stack.extend(widget.winfo_children())
        return boxes

    def test_auto_update_and_headless_are_saved_by_apply(self):
        saved: dict = {}
        old_load, old_save = gui.sc.load_config, gui.sc.save_config
        gui.sc.load_config = lambda: {"client_id": "test", "auto_update": False,
                                      "headless": False}
        gui.sc.save_config = lambda data: saved.update(data)
        self.app._start_numpad_watch = lambda: None
        self.app.restart_listener = lambda: None
        try:
            boxes = self._settings_checkboxes()
            auto = next((b for t, b in boxes.items() if "Install new versions" in t), None)
            head = next((b for t, b in boxes.items() if "Tray only" in t), None)
            self.assertIsNotNone(auto, "Settings has no auto-update checkbox")
            self.assertIsNotNone(head, "Settings has no headless checkbox")
            self.assertIsNotNone(getattr(auto, "_tooltip", None))
            self.assertIsNotNone(getattr(head, "_tooltip", None))
            auto.invoke()
            head.invoke()
            self.root.update()
            win = self.app.settings_win
            apply_btn = None
            stack = [win]
            while stack:
                widget = stack.pop()
                if isinstance(widget, tk.Button) and widget.cget("text") == "Apply":
                    apply_btn = widget
                stack.extend(widget.winfo_children())
            apply_btn.invoke()
            self.root.update()
            self.assertTrue(saved.get("auto_update"))
            self.assertTrue(saved.get("headless"))
        finally:
            gui.sc.load_config, gui.sc.save_config = old_load, old_save

    def test_activation_phrases_setting_saves_and_wakes(self):
        saved: dict = {}
        old_load, old_save = gui.sc.load_config, gui.sc.save_config
        gui.sc.set_wake_phrases(None)            # start from the built-in pair
        gui.sc.load_config = lambda: {"client_id": "test"}
        gui.sc.save_config = lambda data: saved.update(data)
        self.app._start_numpad_watch = lambda: None
        self.app.restart_listener = lambda: None
        handled: list[str] = []
        self.app._handle = handled.append
        try:
            self.app.open_settings()
            win = self.app.settings_win
            deadline = time.time() + 1.0
            while time.time() < deadline and not win.winfo_ismapped():
                self.root.update()
                time.sleep(0.01)
            entries, apply_btn = [], None
            for widget in self._widgets(win):
                if isinstance(widget, tk.Entry):
                    entries.append(widget)
                if isinstance(widget, tk.Button) and widget.cget("text") == "Apply":
                    apply_btn = widget
            self.assertIsNotNone(apply_btn)
            # the phrase boxes are the only entries holding text, not numbers
            phrase_entries = [e for e in entries if not str(e.get() or "").strip(
                ".").isdigit()]
            self.assertEqual(len(phrase_entries), gui.sc.MAX_WAKE_PHRASES,
                             "Settings must show 3 Activation Phrases boxes")
            # prefilled with the phrases in force: slot 1, slot 2, then an empty box
            phrase_entries = [next(e for e in phrase_entries if e.get() == "system command"),
                              next(e for e in phrase_entries if e.get() == "hey spotify"),
                              next(e for e in phrase_entries if not e.get())]
            for entry in phrase_entries:
                self.assertIsNotNone(getattr(entry, "_tooltip", None),
                                     "a phrase box has no hover tooltip")
            phrase_entries[0].delete(0, "end")
            phrase_entries[0].insert(0, "  Hey Jarvis ")
            phrase_entries[1].delete(0, "end")
            phrase_entries[2].delete(0, "end")
            phrase_entries[2].insert(0, "OK, Curator!")
            self.root.update()
            apply_btn.invoke()
            self.root.update()
            self.assertEqual(saved.get("wake_phrases"), ["hey jarvis", "ok curator"])
            self.assertEqual(gui.sc.wake_phrases(), ["hey jarvis", "ok curator"])
            self.assertEqual(self.app.session.config.get("wake_phrases"),
                             ["hey jarvis", "ok curator"],
                             "Apply must update the live session config")
            self.assertEqual([e.get() for e in phrase_entries],
                             ["hey jarvis", "ok curator", ""],
                             "the boxes show what was actually stored")
            # the new phrase really wakes the mic, in standby, with no key held
            self.assertFalse(self.app._wake)
            self.app.handle("Hey Jarvis next")
            self.root.update(); self.app.pump(); self.root.update()
            self.assertEqual(handled, ["next"])
            self.assertTrue(self.app._wake, "'hey jarvis' must open the input window")
            self.assertIsNone(self.app.strip_wake("hey spotify next"),
                              "a phrase removed in Settings must stop waking")
            # the Commands card lists the phrases in force, not the built-in pair
            self.app.open_commands()
            self.root.update()
            labels = []
            for widget in self._widgets(self.app.commands_win):
                try:
                    labels.append(str(widget.cget("text")))
                except tk.TclError:
                    pass
            card = " ".join(labels)
            self.assertIn("hey jarvis <request>", card)
            self.assertIn("ok curator <request>", card)
            self.assertNotIn("hey spotify", card)
            self.app.commands_win.destroy()
        finally:
            gui.sc.load_config, gui.sc.save_config = old_load, old_save
            gui.sc.set_wake_phrases(None)

    def test_headless_mode_never_shows_a_window_and_starts_the_tray(self):
        root = tk.Tk()
        started: list[bool] = []
        old_tray = gui.CuratorApp._start_tray
        gui.CuratorApp._start_tray = lambda app: started.append(True)
        try:
            app = gui.CuratorApp(root, headless=True)
            root.update()
            self.assertTrue(app.headless)
            self.assertEqual(started, [True], "headless mode starts the tray icon")
            self.assertEqual(root.winfo_ismapped(), 0,
                             "the headless window must never be mapped")
            app.quit()
        finally:
            gui.CuratorApp._start_tray = old_tray
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_tray_exit_closes_the_headless_app(self):
        root = tk.Tk()
        stopped: list[bool] = []

        class _FakeIcon:
            def stop(self):
                stopped.append(True)

        old_tray = gui.CuratorApp._start_tray
        gui.CuratorApp._start_tray = lambda app: setattr(app, "_tray", _FakeIcon())
        try:
            app = gui.CuratorApp(root, headless=True)
            self.assertIsNotNone(app._tray)
            app._tray_exit(app._tray, None)      # what the tray menu "Exit" calls
            root.update()
            self.assertEqual(stopped, [True], "Exit stops the tray icon")
            self.assertTrue(app._quitted, "Exit runs the normal quit path")
        finally:
            gui.CuratorApp._start_tray = old_tray
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_quit_can_be_called_twice(self):
        self.app.quit()
        self.app.quit()                 # second close (WM_CLOSE + tray Exit) is a no-op
        self.assertTrue(self.app._quitted)

    def test_auto_update_installs_in_the_background_and_reports(self):
        calls: list[str] = []
        old_check, old_apply = gui.sc.check_for_update, gui.sc.apply_update
        gui.sc.check_for_update = lambda *a, **k: "9.9.9"
        gui.sc.apply_update = lambda *a, **k: (calls.append("applied"), ["curator/curator.py"])[1]
        try:
            self.app._auto_update()
        finally:
            gui.sc.check_for_update, gui.sc.apply_update = old_check, old_apply
        self.assertEqual(calls, ["applied"])
        events = []
        while True:
            try:
                events.append(self.app.events.get_nowait())
            except queue.Empty:
                break
        self.assertTrue(any(kind == "info" and "updated to 9.9.9" in text
                            for kind, text in events), events)

    def test_auto_update_does_nothing_when_up_to_date(self):
        calls: list[str] = []
        old_check, old_apply = gui.sc.check_for_update, gui.sc.apply_update
        gui.sc.check_for_update = lambda *a, **k: None
        gui.sc.apply_update = lambda *a, **k: calls.append("applied") or []
        try:
            self.app._auto_update()
        finally:
            gui.sc.check_for_update, gui.sc.apply_update = old_check, old_apply
        self.assertEqual(calls, [], "no download when there is no newer version")

    # ----------------------------------------------------------- offline
    def test_auto_update_offline_is_skipped_and_never_raises(self):
        old_check = gui.sc.check_for_update

        def offline(**_kw):
            raise OSError("[Errno 11001] getaddrinfo failed")

        gui.sc.check_for_update = offline
        old_log, gui.DEBUG_LOG = gui.DEBUG_LOG, None
        try:
            with tempfile.TemporaryDirectory() as folder:
                gui.DEBUG_LOG = Path(folder) / "debug.log"
                self.app._debug_on = True
                self.app._debug_tail.clear()
                self.app._auto_update()          # the exact worker body
                tail = list(self.app._debug_tail)
        finally:
            gui.sc.check_for_update = old_check
            self.app._debug_on = False
            gui.DEBUG_LOG = old_log
        self.assertTrue(any("auto-update: skipped" in line for line in tail), tail)
        self.assertFalse(self.app._quitted)

    def test_launch_does_not_wait_for_the_update_check(self):
        # Auto-update ON with a slow / unreachable GitHub: the window must open
        # straight away; the check runs in a daemon thread.
        root = tk.Tk()
        old_cfg, old_check = gui.sc.load_config, gui.sc.check_for_update
        old_tray = gui.CuratorApp._start_tray
        gui.CuratorApp._start_tray = lambda app: None
        started, release = threading.Event(), threading.Event()

        def hanging(**_kw):
            started.set()
            release.wait(5.0)
            return None

        gui.sc.load_config = lambda: {"client_id": "test", "redirect_port": 8888,
                                      "auto_update": True}
        gui.sc.check_for_update = hanging
        try:
            begin = time.monotonic()
            app = gui.CuratorApp(root, headless=True)
            self.assertLess(time.monotonic() - begin, 1.5,
                            "a hung update check must never delay launch")
            self.assertTrue(started.wait(2.0), "the check runs in the background")
            app.quit()
        finally:
            release.set()
            gui.sc.load_config, gui.sc.check_for_update = old_cfg, old_check
            gui.CuratorApp._start_tray = old_tray
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_offline_playback_command_explains_no_connection(self):
        original = self.app.session.request

        def down(method, path, **kw):
            raise gui.sc.SpotifyError("Network error talking to Spotify: "
                                      "[Errno 11001] getaddrinfo failed")

        self.app.session.request = down
        try:
            self.app.playback("next")
            for _ in range(60):
                self.root.update()
                self.app.pump()
                time.sleep(0.02)
                if self.app.feed and "offline" in self.app.feed[-1][0].lower():
                    break
        finally:
            self.app.session.request = original
        self.assertIn(gui.OFFLINE_NOTE, self.app.feed[-1][0])
        self.assertFalse(self.app._quitted)

    def test_offline_error_from_a_command_is_reported_as_offline(self):
        original = self.app.session.request

        def down(method, path, **kw):
            raise gui.sc.SpotifyError("Network error talking to Spotify: "
                                      "[Errno 11001] getaddrinfo failed")

        self.app.session.request = down
        try:
            self.app._handle("volume 50")
        finally:
            self.app.session.request = original
        self.app.pump()
        self.assertIn(gui.OFFLINE_NOTE, self.app.feed[-1][0])

    def test_offline_error_messages_are_recognised(self):
        for text in ("Network error talking to Spotify: timed out",
                     "Could not reach Spotify: getaddrinfo failed"):
            self.assertEqual(self.app.friendly_error("play", gui.sc.SpotifyError(text)),
                             gui.OFFLINE_NOTE, text)

    def test_headless_debug_never_opens_a_window(self):
        root = tk.Tk()
        old_tray = gui.CuratorApp._start_tray
        gui.CuratorApp._start_tray = lambda app: None
        old_log = gui.DEBUG_LOG
        with tempfile.TemporaryDirectory() as folder:
            gui.DEBUG_LOG = Path(folder) / "debug.log"
            try:
                app = gui.CuratorApp(root, headless=True)
                app.start_debug()
                root.update()
                self.assertTrue(app._debug_on)
                self.assertIsNone(app._debug_win, "headless must not open the Debug window")
                self.assertFalse(root.winfo_ismapped())
                app.quit()
            finally:
                gui.CuratorApp._start_tray = old_tray
                gui.DEBUG_LOG = old_log
                try:
                    root.destroy()
                except tk.TclError:
                    pass


    # ------------------------------------------- appearance overhaul
    @staticmethod
    def _widgets(root):
        out, stack = [], [root]
        while stack:
            widget = stack.pop()
            out.append(widget)
            stack.extend(widget.winfo_children())
        return out

    @staticmethod
    def _default_appearance(**overrides) -> dict:
        data = {k: (list(v) if isinstance(v, list) else v) for k, v in gui.DEFAULTS.items()}
        data.update(overrides)
        return data

    def _app_with_appearance(self, **overrides):
        """Extra off-screen app built against a temporary appearance.json."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        old_path = gui.APPEARANCE

        def restore():
            gui.APPEARANCE = old_path
            gui.load_appearance()

        self.addCleanup(restore)
        path = Path(folder.name) / "appearance.json"
        path.write_text(json.dumps(self._default_appearance(**overrides)), encoding="utf-8")
        gui.APPEARANCE = path
        gui.load_appearance()
        root = tk.Tk()
        app = gui.CuratorApp(root)

        def close():
            app.quit()
            try:
                root.destroy()
            except tk.TclError:
                pass

        self.addCleanup(close)
        root.update_idletasks()
        return app, root, path

    def test_clock_formats_like_the_example(self):
        self.assertEqual(gui.format_clock(datetime.datetime(2026, 12, 29, 18, 10)),
                         ("6:10 PM", "12/29/26"))
        self.assertEqual(gui.format_clock(datetime.datetime(2026, 1, 5, 0, 5)),
                         ("12:05 AM", "1/5/26"))
        self.assertEqual(gui.format_clock(datetime.datetime(2026, 1, 5, 12, 0)),
                         ("12:00 PM", "1/5/26"))
        self.assertEqual(gui.format_clock(datetime.datetime(2026, 11, 3, 9, 7))[0],
                         "9:07 AM")

    def test_clock_callout_shows_in_the_header_and_can_be_hidden(self):
        self.app._update_clock(force=True)
        self.assertTrue(self.app.clock_label.cget("text"))
        self.assertTrue(self.app.date_label.cget("text"))
        app, _root, _path = self._app_with_appearance(show_clock=False, show_date=False)
        self.assertEqual(app.clock_label.cget("text"), "")
        self.assertEqual(app.date_label.cget("text"), "")

    def test_clock_size_changes_the_font(self):
        app, _root, _path = self._app_with_appearance(clock_size="large")
        time_font, date_font = app._clock_fonts()
        family = gui.pick_family(gui.CLOCK_FONT, "Segoe UI Semibold")
        self.assertEqual(time_font, (family, 13))       # modern face, one point smaller
        self.assertEqual(date_font, gui.fs(10))
        self.assertEqual(self.app._clock_fonts()[0], (family, 8))
        self.assertNotEqual(time_font, self.app._clock_fonts()[0])
        self.assertNotEqual(family, "Segoe UI")        # not the old system face
        self.assertNotEqual(time_font, gui.fs(9, "bold"))

    def test_appearance_file_migrates_legacy_and_sanitises_values(self):
        old_path = gui.APPEARANCE
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "appearance.json"
            try:
                # a pre-overhaul file (no "preset") is ignored -> new defaults
                path.write_text(json.dumps({"bg": "#0a0812", "window": "500x284"}),
                                encoding="utf-8")
                gui.APPEARANCE = path
                theme = gui.load_appearance()
                self.assertEqual(theme["preset"], "nebula")
                self.assertEqual(gui.WINDOW, gui.DEFAULTS["window"])
                # hand-edited nonsense is clamped, never crashes
                path.write_text(json.dumps({
                    "preset": "velvet", "bg": "not-a-colour", "window": "10x10",
                    "glass_opacity": 999, "clock_size": "huge", "log_rows": 7,
                    "text_scale": 133, "motion_fps": 500, "backdrop_accents": [],
                }), encoding="utf-8")
                theme = gui.load_appearance()
                self.assertEqual(theme["preset"], "velvet")
                self.assertEqual(theme["bg"], gui.PRESETS["velvet"]["bg"])
                self.assertEqual(gui.WINDOW, f"{gui.MIN_W}x{gui.MIN_H}")
                self.assertEqual(theme["glass_opacity"], 100)
                self.assertEqual(theme["clock_size"], "small")
                self.assertEqual(theme["log_rows"], 5)
                self.assertEqual(theme["text_scale"], 130)
                self.assertEqual(theme["motion_fps"], 30)
                self.assertEqual(theme["backdrop_accents"],
                                 gui.PRESETS["velvet"]["backdrop_accents"])
            finally:
                gui.APPEARANCE = old_path
                gui.load_appearance()

    def test_preset_backdrop_loads_palette_and_style(self):
        theme = self._default_appearance()
        gui.preset_backdrop(theme, "velvet")
        self.assertEqual(theme["preset"], "velvet")
        self.assertEqual(theme["accent"], gui.PRESETS["velvet"]["accent"])
        self.assertEqual(theme["bg_style"], "silk")
        self.assertIsNot(theme["backdrop_accents"], gui.PRESETS["velvet"]["backdrop_accents"])
        self.assertEqual(theme["backdrop_accents"],
                         gui.PRESETS["velvet"]["backdrop_accents"])

    def test_every_background_style_paints_at_window_size(self):
        base = self._default_appearance()
        for style in gui.BG_STYLES:
            theme = dict(base, bg_style=style, preset="nebula")
            img = gui.paint_backdrop(theme, (320, 200), ["#8B5CF6", "#EC4899", "#22D3EE"])
            self.assertEqual((img.size, img.mode), ((320, 200), "RGB"), style)
        mono = dict(base, preset="mono", bg_style="mono")
        self.assertEqual(gui.paint_backdrop(mono, (64, 48)).getextrema(),
                         ((0, 0), (0, 0), (0, 0)), "mono backdrop is pure black")

    def test_hue_palette_and_extract_palette(self):
        colors = gui.hue_palette(265)
        self.assertEqual(len(colors), 3)
        self.assertTrue(all(len(c) == 7 and c.startswith("#") for c in colors))
        from PIL import Image
        picked = gui.extract_palette(Image.new("RGB", (48, 48), (200, 40, 60)))
        self.assertEqual(len(picked), 1)
        self.assertTrue(picked[0].startswith("#"))
        self.assertEqual(gui.extract_palette(Image.new("RGB", (8, 8), (0, 0, 0))), [])

    def test_window_positions(self):
        class FakeWindow:
            def __init__(self):
                self.geometry_arg = None

            def winfo_screenwidth(self):
                return 1920

            def winfo_screenheight(self):
                return 1080

            def geometry(self, value):
                self.geometry_arg = value

        old = gui.BORDERLESS
        gui.BORDERLESS = False
        try:
            for position, expected in (("top-left", "600x360+24+24"),
                                       ("top-right", "600x360+1296+24"),
                                       ("bottom-left", "600x360+24+626"),
                                       ("bottom-right", "600x360+1296+626"),
                                       ("last", "600x360+140+90")):
                win = FakeWindow()
                REAL_PLACE(win, "600x360", position=position, last=(140, 90))
                self.assertEqual(win.geometry_arg, expected, position)
            win = FakeWindow()
            REAL_PLACE(win, "600x360", position="last", last=(-1, -1))
            self.assertEqual(win.geometry_arg, "600x360+660+325")
        finally:
            gui.BORDERLESS = old

    def test_appearance_editor_has_five_tabs_and_apply_saves_while_open(self):
        with tempfile.TemporaryDirectory() as folder:
            old_path = gui.APPEARANCE
            path = Path(folder) / "appearance.json"
            path.write_text(json.dumps(self._default_appearance()), encoding="utf-8")
            gui.APPEARANCE = path
            try:
                self.app.open_editor()
                win = self.app.editor
                self.assertIsNotNone(win)
                labels = {w.cget("text") for w in self._widgets(win)
                          if isinstance(w, tk.Button)}
                for _key, name in gui.EDITOR_TABS:
                    self.assertIn(name, labels)
                # switching tabs keeps unsaved edits
                self.app._editor_pending["show_date"] = False
                self.app._editor_switch("general", win)
                self.assertFalse(self.app._editor_pending["show_date"])
                # Apply saves to the temp file, keeps the panel open, redraws
                apply_btn = next(w for w in self._widgets(win)
                                 if isinstance(w, tk.Button) and w.cget("text") == "Apply")
                apply_btn.invoke()
                self.root.update()
                self.assertTrue(win.winfo_exists(), "Apply must keep the editor open")
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertFalse(saved["show_date"])
                self.assertEqual(self.app._editor_tab, "general")
                # Reset all fills the pending copy, then Apply restores defaults
                reset_all = next(w for w in self._widgets(win)
                                 if isinstance(w, tk.Button)
                                 and w.cget("text") == "Reset all")
                reset_all.invoke()
                self.root.update()
                self.assertTrue(self.app._editor_pending["show_date"])
                # a bad window size is clamped on Apply
                self.app._editor_pending["window"] = "10x10"
                apply_btn = next(w for w in self._widgets(win)
                                 if isinstance(w, tk.Button) and w.cget("text") == "Apply")
                apply_btn.invoke()
                self.root.update()
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["window"], f"{gui.MIN_W}x{gui.MIN_H}")
                # Close discards anything unsaved
                self.assertTrue(self.app._editor_pending["show_date"])
                self.app._editor_pending["show_date"] = False
                self.app.close_editor()
                self.root.update()
                self.assertIsNone(self.app.editor)
                self.assertIsNone(self.app._editor_pending)
                self.assertTrue(self.app.theme["show_date"])
            finally:
                gui.APPEARANCE = old_path
                gui.load_appearance()

    def test_editor_opens_to_the_right_and_top_aligned_on_every_tab(self):
        # The editor used to be centred on the curator vertically, so every tab
        # (each a different height) made it jump up and down and never line up
        # with the curator. It now hugs the curator's right edge with its top
        # edge in line, on open and on every tab click.
        class FakeAnchor:
            def winfo_rootx(self):
                return gui.virtual_screen()[0] + 1000

            def winfo_rooty(self):
                return gui.virtual_screen()[1] + 1000

            def winfo_width(self):
                return 600

            def winfo_height(self):
                return 360

            def winfo_exists(self):
                return True

        anchor = FakeAnchor()
        x, y = gui.panel_beside(anchor, 460, 500, "right", align="top")
        self.assertEqual(x, anchor.winfo_rootx() + 600 + 10)
        self.assertEqual(y, anchor.winfo_rooty(), "top edge in line with the curator")
        _x, centred = gui.panel_beside(anchor, 460, 500, "right")
        self.assertEqual(centred, anchor.winfo_rooty() + (360 - 500) // 2,
                         "the default stays centred for the other panels")
        self.app.open_editor()
        win = self.app.editor
        self.root.update()
        for key, _label in gui.EDITOR_TABS:
            self.app._editor_switch(key, win)
            self.root.update()
            cx, cy, cw, _ch = gui.window_rect(self.root)
            ex, ey, _ew, _eh = gui.window_rect(win)
            self.assertEqual(ey, cy, f"{key}: top edge must stay in line with the curator")
            self.assertEqual(ex, cx + cw + 10, f"{key}: must sit to the right of the curator")
        self.app.close_editor()

    def test_editor_tab_frames_are_cached_not_rebuilt(self):
        # Rebuilding every widget and re-placing the window per tab click was the
        # lag (150-370 ms). A visited tab's frame is kept - still mapped - and a
        # click only raises it; the chrome (tab buttons, footer) is not rebuilt.
        self.app.open_editor()
        win = self.app.editor
        self.root.update()
        ui = self.app._editor_ui
        theme_frame = ui["frames"]["theme"]
        theme_btn = ui["tab_btns"]["theme"]
        fills: list = []
        real_fill = self.app._editor_fill_tab
        self.app._editor_fill_tab = lambda *a: (fills.append(a[2]), real_fill(*a))
        try:
            self.app._editor_switch("general", win)
            self.root.update()
            general_frame = ui["frames"]["general"]
            self.app._editor_switch("theme", win)
            self.root.update()
            self.assertEqual(fills, ["general"], "only a tab's first visit builds it")
            self.assertIs(ui["frames"]["theme"], theme_frame, "the same frame is reused")
            self.assertIs(ui["tab_btns"]["theme"], theme_btn, "chrome is not rebuilt")
            self.assertTrue(theme_frame.winfo_ismapped())
            self.assertTrue(general_frame.winfo_exists(), "the other tab stays cached")
            host = ui["host"]
            self.assertIs(host.winfo_children()[-1], theme_frame,
                          "the active tab is raised to the top of the stack")
            self.app._editor_switch("general", win)
            self.root.update()
            self.assertIs(host.winfo_children()[-1], general_frame)
        finally:
            self.app._editor_fill_tab = real_fill
            self.app.close_editor()

    def test_preview_checkbox_shows_changes_live_without_saving(self):
        with tempfile.TemporaryDirectory() as folder:
            old_path = gui.APPEARANCE
            path = Path(folder) / "appearance.json"
            path.write_text(json.dumps(self._default_appearance()), encoding="utf-8")
            gui.APPEARANCE = path
            try:
                self.app.theme = gui.load_appearance()
                self.app.open_editor()
                win = self.app.editor
                self.root.update()

                def preview_box():
                    boxes = [w for w in self._widgets(win)
                             if isinstance(w, tk.Checkbutton)]
                    return next((b for b in boxes
                                 if b.cget("text") == "Preview changes live"), None)

                box = preview_box()
                self.assertIsNotNone(box, "the Preview checkbox sits at the bottom")
                self.assertIsNotNone(getattr(box, "_tooltip", None))
                before = path.read_text(encoding="utf-8")
                saved_accent = self.app.theme["accent"]
                box.invoke()                        # tick: preview on
                self.assertTrue(self.app._editor_preview)
                self.app._editor_pending["accent"] = "#ff8800"
                self.app._editor_preview_now()
                self.root.update()
                self.assertEqual(gui.ACCENT, "#ff8800",
                                 "the window is painted with the pending accent")
                self.assertEqual(self.app.theme["accent"], "#ff8800")
                self.assertEqual(path.read_text(encoding="utf-8"), before,
                                 "a preview must never save appearance.json")
                box = preview_box()                 # (the shell was restyled)
                self.assertIsNotNone(box)
                box.invoke()                        # untick: saved theme comes back
                self.root.update()
                self.assertFalse(self.app._editor_preview)
                self.assertEqual(self.app.theme["accent"], saved_accent)
                self.assertEqual(gui.ACCENT, saved_accent)
                self.assertEqual(self.app._editor_pending["accent"], "#ff8800",
                                 "the unsaved edit stays in the panel")
                self.assertEqual(path.read_text(encoding="utf-8"), before)
            finally:
                self.app.close_editor()
                gui.APPEARANCE = old_path
                self.app.theme = gui.load_appearance()

    def test_panel_headers_have_no_bullet(self):
        def texts(widget):
            out = []
            for item in self._widgets(widget):
                try:
                    out.append(str(item.cget("text")))
                except tk.TclError:
                    pass
            return out

        self.app.open_editor()
        for key, _label in gui.EDITOR_TABS:
            self.app._editor_switch(key, self.app.editor)
        editor_texts = texts(self.app.editor)
        self.assertIn("Appearance", editor_texts)
        self.assertEqual([t for t in editor_texts if "\u25cf" in t], [],
                         "no bullet in the Appearance header")
        self.app.open_shortcuts()
        shortcut_texts = texts(self.app.shortcuts_win)
        self.assertIn("Keyboard shortcuts", shortcut_texts)
        self.assertFalse([t for t in shortcut_texts if "\u25cf" in t])
        self.app._close_shortcuts(self.app.shortcuts_win)
        self.app.open_commands()
        command_texts = texts(self.app.commands_win)
        self.assertIn("Commands", command_texts)
        self.assertFalse([t for t in command_texts if "\u25cf" in t])
        self.app.commands_win.destroy()
        self.app.open_settings()
        self.root.update()
        settings_texts = texts(self.app.settings_win)
        self.assertIn("Settings", settings_texts)
        self.assertFalse([t for t in settings_texts if "\u25cf" in t])
        self.app.settings_win.destroy()
        old_log, gui.DEBUG_LOG = gui.DEBUG_LOG, None
        with tempfile.TemporaryDirectory() as folder:
            gui.DEBUG_LOG = Path(folder) / "debug.log"
            try:
                self.app.toggle_debug()
                self.root.update()
                debug_texts = texts(self.app._debug_win)
                self.assertIn("Debug", debug_texts)
                self.assertFalse([t for t in debug_texts if "\u25cf" in t])
            finally:
                if self.app._debug_on:
                    self.app.stop_debug()
                gui.DEBUG_LOG = old_log
        self.app.close_editor()

    def test_shortcuts_panel_opens(self):
        self.app.open_shortcuts()
        self.root.update()
        win = self.app.shortcuts_win
        self.assertIsNotNone(win)
        self.assertTrue(win.winfo_exists())
        self.app._close_shortcuts(win)
        self.assertIsNone(self.app.shortcuts_win)

    def test_accessibility_and_player_settings_on_a_fresh_app(self):
        app, root, _path = self._app_with_appearance(
            text_scale=130, larger_buttons=True, log_rows=10, vinyl=True,
            always_on_top=True, position="top-left")
        self.assertEqual(app.play_btn.WIDTH, 32)
        self.assertIsNotNone(app.vinyl_holder)
        self.assertIsNotNone(app._vinyl_img)
        self.assertEqual(int(app.log.cget("height")), 10)
        self.assertEqual(tkfont.Font(font=app.mic_btn.cget("font")).cget("size"), 12)
        line = app._log_font.metrics("linespace")
        self.assertEqual(root.winfo_height(), 360 + 5 * line)
        # the Log button still expands to the newest 99 entries
        for index in range(120):
            app._feed_add(f"row {index}", "info")
        app.toggle_log()
        root.update()
        rows = app.log.get("1.0", "end-1c").splitlines()
        self.assertEqual(len(rows), gui.FEED_EXPANDED)
        self.assertEqual(rows[-1], "row 119")

    def test_theme_rebuild_keeps_clock_and_log_working(self):
        app, root, _path = self._app_with_appearance(preset="velvet", bg_style="silk",
                                                     show_clock=True, show_date=True)
        self.assertEqual(app.theme["preset"], "velvet")
        app.rebuild()
        root.update()
        self.assertTrue(app.clock_label.cget("text"), "clock text survives a rebuild")
        self.assertTrue(app.date_label.cget("text"))
        self.assertNotEqual(app.bg_canvas.find_withtag("bg"), ())
        self.assertIsNotNone(app._bg_photo)

    def test_log_and_command_box_share_one_panel_without_a_divider(self):
        self.root.update()
        specs = self.app._panel_specs()
        self.assertEqual(len(specs), 3,
                         "player card + toolbar bar + one merged log/command shell")
        shell = next(s for s in specs if isinstance(s["fill"], tuple))
        self.assertEqual(shell["fill"], (gui.LOG_BG, gui.ENTRY_BG))
        x, y, w, h = shell["rect"]
        entry = self.app.entry_row
        log_wrap = self.app.log_wrap
        self.assertLessEqual(x, log_wrap.winfo_x() - 8)
        self.assertLessEqual(y, log_wrap.winfo_y() - 8)
        self.assertGreaterEqual(x + w, entry.winfo_x() + entry.winfo_width() + 6)
        self.assertGreaterEqual(y + h, entry.winfo_y() + entry.winfo_height() + 6)
        # the old separate command-line panel (whose top edge drew the divider) is gone
        for spec in specs:
            self.assertNotEqual(spec["fill"], gui.ENTRY_BG,
                                "no separate command-line panel with its own outline")

    def test_log_input_seam_is_a_fade_not_a_band(self):
        # The gap between the log box and the input box shows the shell fill. It used
        # to show the backdrop (shell gradient + sheen) as a flat, lighter band that
        # read as a solid line. Now the shell fill is flat log colour above the gap,
        # blends across it and is flat input colour below it.
        self.root.update()
        shell = next(s for s in self.app._panel_specs() if isinstance(s["fill"], tuple))
        self.assertIn("fade", shell, "the merged shell carries the log/input seam")
        top, bottom = shell["fade"]
        self.assertEqual(top, self.app.log_wrap.winfo_y() + self.app.log_wrap.winfo_height())
        self.assertEqual(bottom, self.app.entry_row.winfo_y())
        self.assertGreater(bottom, top, "there is a gap between the log box and the input")
        from PIL import Image
        fill_top, fill_bot = (0x10, 0x10, 0x20), (0x30, 0x30, 0x60)
        spec = {"rect": (0, 0, 120, 100), "radius": 2, "fill": ("#101020", "#303060"),
                "border": "#000000", "border_alpha": 0, "fade": (45.0, 55.0)}
        for theme in ({"preset": "mono"}, {"preset": "nebula"}):
            out = gui.draw_stage_panels(Image.new("RGB", (120, 100), (0, 0, 0)),
                                        [dict(spec)], theme)
            col = [out.getpixel((60, y)) for y in range(100)]
            band = col[45:55]                 # the fade rows (t < 1)
            self.assertGreater(sum(band[-1]), sum(band[0]),
                               "the gap blends from the log colour to the input colour")
            for a, b in zip(band, band[1:]):
                self.assertLessEqual(sum(a), sum(b) + 1, f"the fade stepped back: {a} -> {b}")
            for row in band:
                self.assertTrue(all(x <= y + 1 for x, y in zip(row, fill_bot)),
                                f"no row in the gap is brighter than the input colour: {row}")
            if theme["preset"] == "mono":      # no sheen: the flats are exact
                self.assertEqual(len(set(col[40:44])), 1, "flat log colour above the gap")
                self.assertEqual(len(set(col[56:60])), 1, "flat input colour below the gap")
                for row in col[40:44]:
                    self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(row, fill_top)), row)
                for row in col[56:60]:
                    self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(row, fill_bot)), row)

    def test_log_rows_fade_gently_near_the_command_box(self):
        for index in range(14):
            self.app._feed_add(f"row {index} with a little extra text",
                               "cmd" if index % 2 else "ok")
        self.root.update()
        self.app._apply_log_fade()
        log = self.app.log
        top = int(str(log.index("@0,0")).split(".")[0])
        total = int(str(log.index("end-1c")).split(".")[0])
        visible = [n for n in range(top, total + 1) if log.dlineinfo(f"{n}.0")]
        self.assertGreaterEqual(len(visible), 4)
        faded = {}
        for line in visible:
            tags = [t for t in log.tag_names(f"{line}.0") if t.startswith("fade_")]
            if tags:
                faded[line] = tags[0]
        self.assertTrue(faded, "rows near the bottom should carry a fade shade")
        self.assertNotIn(visible[0], faded, "the top row is never faded")
        self.assertIn(visible[-1], faded, "the lowest visible row fades")
        # the fade is only ever a blend toward the log colour, capped at FADE_MAX:
        # no shade is allowed to swallow a row (it stays at least half-contrast)
        colours = self.app._feed_colours()
        self.assertEqual(len(self.app._fade_tag_names),
                         len(colours) * self.app.FADE_STEPS)
        for name in self.app._fade_tag_names:
            base = colours[name.split("_")[1]]
            foreground = log.tag_cget(name, "foreground")
            full = gui._colour_distance(base, gui.LOG_BG)
            shown = gui._colour_distance(foreground, gui.LOG_BG)
            self.assertGreaterEqual(shown, (1.0 - self.app.FADE_MAX) * full - 1.0, name)
            self.assertLessEqual(shown, full + 1.0, name)
        # scrolling moves the fade with the view, not with a fixed row number
        self.app._log_scroll(-4)
        self.root.update()
        new_bottom = max(n for n in range(1, total + 1) if log.dlineinfo(f"{n}.0"))
        self.assertTrue(any(t.startswith("fade_")
                            for t in log.tag_names(f"{new_bottom}.0")))

    # ---------------------------------------------- header / toolbar polish
    def test_window_controls_blend_into_the_header(self):
        """Minimise / close are bare glyphs on the header colour - no box."""
        self.root.update()
        head = self.app.head
        band = str(head.cget("bg"))
        chips = [w for w in head.winfo_children()
                 if w.winfo_class() == "Label" and w.cget("text") in ("\u2715", "\u2013")]
        self.assertEqual(len(chips), 2)
        for chip in chips:
            self.assertIs(chip.master, head, "no wrapper frame around the glyph")
            self.assertEqual(str(chip.cget("bg")), band)

    def test_clock_time_sits_right_above_the_date_inside_the_header(self):
        self.app._update_clock(force=True)
        self.root.update()
        clock, date = self.app.clock_label, self.app.date_label
        gap = date.winfo_y() - (clock.winfo_y() + clock.winfo_height())
        self.assertGreaterEqual(gap, 0)
        self.assertLessEqual(gap, 4, "the time should sit right above the date")
        box = self.app.clock_box
        self.assertGreaterEqual(box.winfo_y(), 0)
        self.assertLessEqual(box.winfo_y() + box.winfo_height(),
                             self.app.head.winfo_height(), "callout is not clipped")

    def test_mic_ring_is_a_touch_bigger(self):
        self.assertEqual(gui.RING, 24)
        self.root.update()
        self.assertEqual(self.app.dot.winfo_width(), gui.RING)
        self.assertEqual(self.app.dot.winfo_height(), gui.RING)

    def test_toolbar_boxes_share_one_height_and_even_gaps(self):
        """Cmds..Log + the cog and the right-hand cluster sit on one aligned row."""
        self.root.update()
        items = [w for w in self.app.tools_row.winfo_children()
                 if w.winfo_class() in ("Frame", "Canvas")]
        self.assertEqual(len(items), 6,
                         "Cmds, Theme, the cog and Debug, Log + the transport frame")
        for box in items:
            self.assertEqual(box.winfo_height(), 20)
            self.assertEqual(box.winfo_y(), 0)
        gaps = [items[i + 1].winfo_x() - (items[i].winfo_x() + items[i].winfo_width())
                for i in range(4)]
        self.assertEqual(gaps, [5, 5, 5, 5])
        # the right cluster, in the player's order: shuffle, back, play/pause, next,
        # repeat, then the Mic button
        transport = self.app.prev_btn.master
        kids = list(transport.winfo_children())
        self.assertEqual(kids, [self.app.shuffle_btn, self.app.prev_btn, self.app.play_btn,
                                self.app.next_btn, self.app.repeat_btn,
                                self.app.mic_btn._edge_frame])
        for kid in kids:
            self.assertEqual(kid.winfo_height(), 20)
            self.assertEqual(kid.winfo_y(), 0)
        for left, right in zip(kids, kids[1:]):
            self.assertEqual(right.winfo_x() - (left.winfo_x() + left.winfo_width()), 5)
        self.assertAlmostEqual(transport.winfo_x() + transport.winfo_width(),
                               self.app.tools_row.winfo_width(), delta=1,
                               msg="Mic is the last button on the right")

    def test_cog_takes_the_setup_button_s_place_and_opens_settings(self):
        """No 'Setup' text button any more: a transport-style cog opens Settings."""
        self.root.update()
        texts = [w.cget("text") for w in self.app.tools_row.winfo_children()
                 if w.winfo_class() == "Frame"
                 for w in w.winfo_children() if w.winfo_class() == "Button"]
        self.assertNotIn("Setup", texts)
        self.assertNotIn("Mic", texts)        # Mic moved to the right-hand cluster
        cog = self.app.cog_btn
        self.assertIsInstance(cog, gui.IconButton)
        self.assertEqual(cog.icon, "cog")
        self.assertIs(cog.master, self.app.tools_row, "the cog lives in the left group")
        box = cog.bbox("all")
        self.assertIsNotNone(box)
        left, top, right, bottom = box
        self.assertAlmostEqual((left + right) / 2, cog.WIDTH / 2, delta=1.5)
        self.assertAlmostEqual((top + bottom) / 2, cog.HEIGHT / 2, delta=1.5)
        self.assertIsNotNone(getattr(cog, "_tooltip", None), "the cog has a tooltip")
        self.assertIn("Setup", cog._tooltip.text)
        self.assertEqual(cog.command.__name__, "open_settings")
        self.assertIs(cog.command.__self__, self.app, "the cog opens this app's Settings")

    def test_player_ends_under_the_bar_and_the_toolbar_sits_below_untouched(self):
        """The card holds only the player; the button bar is its own panel below."""
        self.root.update()
        origin = self.root.winfo_rooty()        # panel rects are window-relative
        bar = self.app.progress
        bar_bottom = bar.winfo_rooty() - origin + bar.winfo_height()
        card = self.app.card
        card_bottom = card.winfo_rooty() - origin + card.winfo_height()
        self.assertLessEqual(card_bottom - bar_bottom, 2,
                             "the player card ends just below the progress bar")
        self.assertNotIn(self.app.tools, list(card.winfo_children()),
                         "the toolbar must not live inside the player card")
        self.assertEqual(card.winfo_height(), 89,
                         "8 px top pad + the 81 px player - no toolbar inside the card")
        specs = self.app._panel_specs()
        self.assertEqual(len(specs), 3, "player card + toolbar bar + log shell")
        card_panel, tools_panel, shell = specs
        card_l, card_t, card_w, card_h = card_panel["rect"]
        tools_l, tools_t, tools_w, tools_h = tools_panel["rect"]
        self.assertEqual(tools_panel["fill"], card_panel["fill"])
        self.assertEqual((tools_l, tools_w), (card_l, card_w),
                         "the toolbar panel lines up with the card panel")
        self.assertGreaterEqual(tools_t - (card_t + card_h), 4,
                                "the player panel and the toolbar panel must not touch")
        self.assertGreaterEqual(shell["rect"][1] - (tools_t + tools_h), 4,
                                "the toolbar panel and the log shell must not touch")
        self.assertGreaterEqual(card_t + card_h - bar_bottom, 4,
                                "the card panel still pads the bar - it never clips it")
        self.assertLessEqual(card_t + card_h - bar_bottom, 12,
                             "the player panel ends just below the progress bar")

    def test_panel_corners_are_antialiased(self):
        from PIL import Image
        img = Image.new("RGB", (80, 80), (0, 0, 0))
        specs = [{"rect": (8, 8, 64, 64), "radius": 14, "fill": "#808080",
                  "border": "#ffffff", "border_alpha": 60}]
        out = gui.draw_stage_panels(img, specs, {"preset": "nebula"})
        # the corner square crosses the rounded arc: an antialiased corner blends
        # fill, rim and background, so it must show many shades - not two steps
        corner = {out.getpixel((x, y)) for x in range(8, 22) for y in range(8, 22)}
        self.assertGreater(len(corner), 12, "corner should blend, not step")
        self.assertLess(sum(out.getpixel((9, 9))) / 3, 60, "corner apex stays backdrop")
        self.assertGreater(sum(out.getpixel((40, 40))) / 3, 110, "panel interior is filled")
        # a panel hugging the window edge is clipped, never an error
        edge = gui.draw_stage_panels(
            Image.new("RGB", (40, 40), (0, 0, 0)),
            [{"rect": (-4, -4, 30, 30), "radius": 8, "fill": "#808080",
              "border": "#ffffff"}], {"preset": "mono"})
        self.assertEqual(edge.size, (40, 40))

    # ------------------------------------------- section gap / text casing
    def test_header_and_player_card_do_not_touch(self):
        """A clear gap between the header and the player card's top edge."""
        self.root.update()
        card = self.app._panel_specs()[0]
        gap = card["rect"][1] - self.app.head.winfo_height()
        self.assertGreaterEqual(gap, 8, "the card panel must sit clear of the header")
        # the gap came out of the log's spare height: window, header and card keep size
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), (600, 360))
        self.assertEqual(self.app.head.winfo_height(), 40)
        self.assertEqual(self.app.card.winfo_height(), 89)
        for index in range(8):
            self.app._feed_add(f"row {index}", "ok")
        self.root.update()
        log = self.app.log
        total = int(str(log.index("end-1c")).split(".")[0])
        visible = [n for n in range(1, total + 1) if log.dlineinfo(f"{n}.0")]
        self.assertGreaterEqual(len(visible), gui.FEED_LINES)

    def test_player_card_and_log_shell_do_not_touch(self):
        """A clear gap between the toolbar panel and the merged log shell."""
        self.root.update()
        _card, tools_panel, shell = self.app._panel_specs()
        tools_bottom = tools_panel["rect"][1] + tools_panel["rect"][3]
        self.assertGreaterEqual(shell["rect"][1] - tools_bottom, 4,
                                "the toolbar panel and the log shell must not touch")
        # the gap came out of the log's spare height: window and card keep size
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), (600, 360))
        self.assertEqual(self.app.card.winfo_height(), 89)
        for index in range(8):
            self.app._feed_add(f"row {index}", "ok")
        self.root.update()
        log = self.app.log
        total = int(str(log.index("end-1c")).split(".")[0])
        visible = [n for n in range(1, total + 1) if log.dlineinfo(f"{n}.0")]
        self.assertGreaterEqual(len(visible), gui.FEED_LINES)

    def test_idle_card_says_nothing_playing_in_title_case(self):
        self.assertEqual(self.app.track.cget("text"), "Nothing Playing")
        self.app.update_now({"title": "nothing playing", "artists": "", "total": 0,
                             "progress": 0, "playing": False, "uri": "", "art": None})
        self.root.update()
        self.assertEqual(self.app.track.cget("text"), "Nothing Playing")
        self.assertEqual(self.app._now_title, gui.NO_TRACK, "sentinel stays internal")
        self.app.update_next({"title": "", "artists": "", "art": None, "total": 0})
        self.root.update()
        self.assertEqual(self.app.next_title.cget("text"), "Queue Empty")

    def test_feedback_lines_are_sentences_with_a_capital_first_letter(self):
        self.assertEqual(gui.sentence_case("playing Velvet Static"), "Playing Velvet Static")
        self.assertEqual(gui.sentence_case("Already done"), "Already done")
        self.assertEqual(gui.sentence_case("  queued: One - B"), "  Queued: One - B")
        self.assertEqual(gui.sentence_case("'quoted'"), "'quoted'")
        self.app.write("settings saved - key, device and model applied", "info")
        self.assertEqual(self.app.feed[-1][0].strip(),
                         "Settings saved - key, device and model applied")

    def test_a_heard_command_leaves_one_log_row_not_two(self):
        # Whisper writes commands in lower case; the raw "heard" row (which is
        # shown sentence-cased) must be replaced by the "› command" row whatever
        # its capitalisation, not left above it as a second message.
        self.app._handle = lambda phrase: None
        for phrase, shown in (("next", "› next"), ("Next", "› Next"),
                              ("play worth it", "› play worth it")):
            self.app.set_wake(True)             # hands-free window open
            before = len(self.app.feed)
            self.app.handle(phrase)
            self.root.update(); self.app.pump(); self.root.update()
            self.app.set_wake(False)
            rows = [(text.strip(), tag) for text, tag in self.app.feed[before:]]
            self.assertEqual(rows, [(shown, "cmd")], phrase)

    def test_the_same_voice_command_twice_still_shows_both(self):
        self.app._handle = lambda phrase: None
        self.app.set_wake(True)
        before = len(self.app.feed)
        self.app.handle("next")
        self.root.update(); self.app.pump(); self.root.update()
        self.app.handle("next")
        self.root.update(); self.app.pump(); self.root.update()
        self.app.set_wake(False)
        rows = [text.strip() for text, _tag in self.app.feed[before:]]
        self.assertEqual(rows, ["› next", "› next"])

    def test_settings_and_editor_labels_are_title_case(self):
        self.app.open_editor()
        win = self.app.editor
        self.app._editor_switch("general", win)
        self.root.update()
        labels = {w.cget("text") for w in self._widgets(win)
                  if isinstance(w, tk.Label)}
        for wanted in ("Show Clock", "Show Date", "Clock Size", "Frame Rate"):
            self.assertIn(wanted, labels)
        self.app.close_editor()


class SetupWizardTests(unittest.TestCase):
    """First-run wizard: Client ID validation/save, login gate, Finish gate."""

    GOOD = "0123456789abcdef0123456789abcdef"

    def setUp(self):
        import setup_wizard
        self.sw = setup_wizard
        self._tmp = tempfile.TemporaryDirectory()
        self._old_config = gui.sc.CONFIG_PATH
        self._old_token = gui.sc.TOKEN_PATH
        self._old_legacy = gui.sc.LEGACY_TOKEN_PATH
        tmp = Path(self._tmp.name)
        gui.sc.CONFIG_PATH = tmp / "config.json"
        gui.sc.TOKEN_PATH = tmp / ".curator_token.json"
        gui.sc.LEGACY_TOKEN_PATH = tmp / ".spotify_token.json"

    def tearDown(self):
        gui.sc.CONFIG_PATH = self._old_config
        gui.sc.TOKEN_PATH = self._old_token
        gui.sc.LEGACY_TOKEN_PATH = self._old_legacy
        self._tmp.cleanup()

    def _write_token(self):
        gui.sc.TOKEN_PATH.write_text(json.dumps(
            {"access_token": "a", "refresh_token": "r",
             "expires_at": time.time() + 3600}), encoding="utf-8")

    def test_needs_setup_reports_config_then_login_then_none(self):
        self.assertEqual(self.sw.needs_setup(), "config")
        self.sw.save_client_id(self.GOOD)
        self.assertEqual(self.sw.needs_setup(), "login")
        self._write_token()
        self.assertIsNone(self.sw.needs_setup())

    def test_save_keeps_existing_settings_and_normalises_the_id(self):
        gui.sc.CONFIG_PATH.write_text(json.dumps(
            {"client_id": "PASTE_YOUR_CURATOR_CLIENT_ID_HERE", "statsfm_user": "[USER]",
             "mic_device": 3}), encoding="utf-8")
        saved = self.sw.save_client_id("  " + self.GOOD.upper() + "  ")
        data = json.loads(gui.sc.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved, self.GOOD)
        self.assertEqual(data["client_id"], self.GOOD)
        self.assertEqual(data["statsfm_user"], "[USER]")
        self.assertEqual(data["mic_device"], 3)

    def test_broken_config_is_kept_aside_then_replaced(self):
        gui.sc.CONFIG_PATH.write_text("{broken", encoding="utf-8")
        self.sw.save_client_id(self.GOOD)
        broken = gui.sc.CONFIG_PATH.with_name("config.json.broken")
        self.assertTrue(broken.exists())
        self.assertEqual(broken.read_text(encoding="utf-8"), "{broken")
        data = json.loads(gui.sc.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["client_id"], self.GOOD)

    def test_window_walks_the_steps_and_unlocks_finish(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        try:
            wizard = self.sw.SetupWizard(root, run_mainloop=False)
            root.geometry(f"+{OFF_X}+{OFF_Y}")     # parked off-screen before its first map
            root.update_idletasks()
            self.assertEqual(str(wizard.finish_btn.cget("state")), "disabled",
                             "Finish must wait for the Client ID and the sign-in")

            wizard.entry.delete(0, "end")
            wizard.entry.insert(0, "not-a-client-id")
            wizard._save_client()
            self.assertEqual(wizard.step2_status.cget("fg"), self.sw.ERR)
            self.assertFalse(gui.sc.CONFIG_PATH.exists(), "a bad id must not be saved")

            wizard.entry.delete(0, "end")
            wizard.entry.insert(0, self.GOOD)
            wizard._save_client()
            self.assertEqual(wizard.step2_status.cget("fg"), self.sw.OK)
            self.assertTrue(gui.sc.CONFIG_PATH.exists())
            self.assertEqual(str(wizard.finish_btn.cget("state")), "disabled",
                             "still needs the sign-in")

            self._write_token()
            wizard._refresh()
            self.assertEqual(str(wizard.finish_btn.cget("state")), "normal")
            self.assertEqual(str(wizard.signin_btn.cget("state")), "disabled",
                             "already signed in: nothing left to do")

            wizard._finish()
            self.assertTrue(wizard.done)
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_library_progress_updates_the_step_status(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        try:
            wizard = self.sw.SetupWizard(root, run_mainloop=False)
            root.geometry(f"+{OFF_X}+{OFF_Y}")
            wizard.results.put(("collect_progress", True, "Liked songs: 50 / 502"))
            wizard._poll()
            self.assertEqual(wizard.step4_status.cget("text"), "Liked songs: 50 / 502")
            wizard.results.put(("collect", True, ""))
            wizard._poll()
            self.assertIn("Library indexed", wizard.step4_status.cget("text"))
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_speech_models_table_names_sizes_and_a_recommendation(self):
        models = gui.sc.SPEECH_MODELS
        self.assertEqual([m["name"] for m in models], ["tiny.en", "base.en", "small.en"])
        self.assertEqual(gui.sc.RECOMMENDED_MODEL, "tiny.en")
        self.assertEqual(sum(1 for m in models if m["recommended"]), 1,
                         "exactly one model is marked recommended")
        self.assertEqual([m["size_mb"] for m in models], [75, 140, 465],
                         "download sizes shown in the installer and the wizard")
        self.assertTrue(all(m["size_mb"] > 0 and m["speed"] and m["notes"]
                            for m in models))
        lines = gui.sc.speech_model_lines()
        self.assertEqual(len(lines), 3)
        self.assertIn("~75 MB", lines[0])
        self.assertIn("RECOMMENDED", lines[0])
        self.assertIn("~140 MB", lines[1])
        self.assertNotIn("RECOMMENDED", lines[1])
        self.assertIn("~465 MB", lines[2])

    def test_save_speech_model_keeps_other_settings_and_turns_local_stt_on(self):
        gui.sc.CONFIG_PATH.write_text(json.dumps(
            {"client_id": self.GOOD, "mic_device": 3,
             "local_stt": {"enabled": False, "model": "tiny.en"}}), encoding="utf-8")
        self.assertEqual(self.sw.save_speech_model("base.en"), "base.en")
        data = json.loads(gui.sc.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["local_stt"], {"enabled": True, "model": "base.en"})
        self.assertEqual(data["client_id"], self.GOOD)
        self.assertEqual(data["mic_device"], 3)
        with self.assertRaises(ValueError):
            self.sw.save_speech_model("giant.en")

    def test_wizard_offers_the_model_breakdown_and_saves_the_choice(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        try:
            wizard = self.sw.SetupWizard(root, run_mainloop=False)
            root.geometry(f"+{OFF_X}+{OFF_Y}")
            root.update_idletasks()
            self.assertEqual(wizard.model_var.get(), "tiny.en",
                             "the recommended model is preselected")
            labels = {name: str(btn.cget("text"))
                      for name, btn in wizard.model_buttons.items()}
            self.assertEqual(set(labels), {"tiny.en", "base.en", "small.en"})
            self.assertIn("~75 MB", labels["tiny.en"])
            self.assertIn("recommended", labels["tiny.en"])
            self.assertIn("~140 MB", labels["base.en"])
            self.assertIn("~465 MB", labels["small.en"])
            wizard.model_var.set("small.en")
            wizard._save_model()
            self.assertEqual(wizard.step5_status.cget("fg"), self.sw.OK)
            self.assertIn("~465 MB", wizard.step5_status.cget("text"))
            data = json.loads(gui.sc.CONFIG_PATH.read_text(encoding="utf-8"))
            self.assertEqual(data["local_stt"], {"enabled": True, "model": "small.en"})
            root.destroy()
            # reopening the wizard shows the saved choice, not the default
            again = tk.Tk()
            try:
                second = self.sw.SetupWizard(again, run_mainloop=False)
                again.geometry(f"+{OFF_X}+{OFF_Y}")
                self.assertEqual(second.model_var.get(), "small.en")
            finally:
                try:
                    again.destroy()
                except tk.TclError:
                    pass
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)