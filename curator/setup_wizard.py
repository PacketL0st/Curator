"""First-run setup wizard: Client ID -> Spotify sign-in -> library index -> speech model.

Shown once by curator_gui when config.json has no Client ID or there is no
login token yet, so a fresh install never stops at a bare error message.
Standalone Tk window (it does not import curator_gui, so there is no circular
import); the colours are the app's default "Nebula Glass" theme.
"""
from __future__ import annotations

import argparse
import json
import queue
import re
import threading
import tkinter as tk
import webbrowser
from typing import Optional

import curator as sc

DASHBOARD_URL = "https://developer.spotify.com/dashboard"
CLIENT_ID_RE = re.compile(r"^[0-9a-f]{32}$")   # Spotify Client IDs: 32 hex characters

# The default Nebula Glass palette (same hex values as curator_gui.PRESETS).
BG = "#07060F"
PANEL = "#15122B"
PANEL2 = "#221C3E"
ENTRY_BG = "#14112E"
TEXT = "#F6F3FF"
MUTED = "#BAB2DC"
ACCENT = "#22D3EE"
ACCENT2 = "#F472B6"
OK = "#34D399"
ERR = "#FB7185"


# --------------------------------------------------------------------------- #
# State helpers (no Tk - unit-testable on their own)
# --------------------------------------------------------------------------- #


def configured_port() -> int:
    """The redirect port from config.json when readable, else the default."""
    try:
        raw = json.loads(sc.CONFIG_PATH.read_text(encoding="utf-8-sig"))
        return int(raw.get("redirect_port") or sc.DEFAULT_PORT)
    except Exception:  # noqa: BLE001 - missing/broken config -> default port
        return sc.DEFAULT_PORT


def redirect_uri() -> str:
    """The exact redirect URI a user enters in their Spotify app."""
    return f"http://127.0.0.1:{configured_port()}/callback"


def validate_client_id(text: str) -> Optional[str]:
    """None when `text` is a usable Client ID, else the sentence to show."""
    value = (text or "").strip()
    if not value:
        return "Paste the Client ID from your Spotify app here."
    if CLIENT_ID_RE.match(value.lower()):
        return None
    return "A Client ID is 32 letters and numbers (0-9, a-f). Copy it from your app's page in the dashboard."


def _merge_config(**changes) -> None:
    """Update config.json with `changes`, keeping every other setting.

    Starts from config.example.json's defaults when there is no config yet, so
    the new file documents every setting. An unreadable config.json is kept
    beside the new one as config.json.broken rather than silently lost.
    """
    defaults: dict = {}
    example = sc.CONFIG_PATH.with_name("config.example.json")
    if example.exists():
        try:
            loaded = json.loads(example.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                defaults = loaded
        except (json.JSONDecodeError, OSError):
            defaults = {}

    existing: dict = {}
    if sc.CONFIG_PATH.exists():
        try:
            loaded = json.loads(sc.CONFIG_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                existing = loaded
        except json.JSONDecodeError:
            try:
                sc.CONFIG_PATH.replace(sc.CONFIG_PATH.with_name("config.json.broken"))
            except OSError:
                pass
        except OSError:
            pass

    config = {**defaults, **existing, **changes}
    sc.save_config(config)


def save_client_id(text: str) -> str:
    """Write the Client ID into config.json (keeping every other setting).

    Returns the normalised Client ID; raises ValueError with a message.
    """
    error = validate_client_id(text)
    if error:
        raise ValueError(error)
    client_id = text.strip().lower()
    _merge_config(client_id=client_id)
    return client_id


def _read_existing() -> dict:
    """The current config.json as a dict ({} when missing or unreadable)."""
    if not sc.CONFIG_PATH.exists():
        return {}
    try:
        loaded = json.loads(sc.CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def save_speech_model(name: str) -> str:
    """Write the chosen speech-recognition model into config.json.

    Keeps every other setting; turns local speech recognition on (the model is
    only ever used locally). Returns the model name; raises ValueError for a
    model that is not offered.
    """
    row = sc.speech_model(name)
    if row is None:
        offered = ", ".join(m["name"] for m in sc.SPEECH_MODELS)
        raise ValueError(f"Unknown speech model {name!r}. Choose one of: {offered}.")
    stt = dict(_read_existing().get("local_stt") or {})
    stt.update({"enabled": True, "model": row["name"]})
    _merge_config(local_stt=stt)
    return row["name"]


def _has_client() -> bool:
    try:
        return bool(str(sc.load_config().get("client_id") or "").strip())
    except sc.SpotifyError:
        return False


def _has_token() -> bool:
    try:
        sc.load_token()
        return True
    except sc.SpotifyError:
        return False


def needs_setup() -> Optional[str]:
    """'config' (no Client ID), 'login' (no saved token), or None when ready."""
    if not _has_client():
        return "config"
    if not _has_token():
        return "login"
    return None


# --------------------------------------------------------------------------- #
# The window
# --------------------------------------------------------------------------- #


class SetupWizard:
    """One window, five numbered steps. Finish unlocks once 1-3 are done."""

    WIDTH = 660

    def __init__(self, root: tk.Misc, *, run_mainloop: bool = True):
        self.root = root
        self.done = False
        self.results: "queue.Queue[tuple[str, bool, str]]" = queue.Queue()
        self._login_busy = False
        self._collect_busy = False
        self._poll_id = None
        self._build()
        self._refresh()
        if run_mainloop:
            self._poll()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = self.root
        root.configure(bg=BG)
        root.title("Curator Setup")
        try:
            icon = sc.HERE / "branding" / "curator.ico"
            if icon.exists():
                root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass
        try:
            root.protocol("WM_DELETE_WINDOW", self._cancel)
        except tk.TclError:
            pass

        # The footer is packed first so Finish / Cancel stay visible when the
        # screen is shorter than the five cards; the cards scroll in a canvas.
        footer = tk.Frame(root, bg=BG)
        footer_pady = (8, 14)                  # top, bottom (counted in the height)
        footer.pack(side="bottom", fill="x", padx=18, pady=footer_pady)
        self.scroll_canvas = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        self.scroll_canvas.pack(side="top", fill="both", expand=True)
        self.body = tk.Frame(self.scroll_canvas, bg=BG)
        self._canvas_window = self.scroll_canvas.create_window(
            (0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.scroll_canvas.configure(
            scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind("<Configure>", lambda e: self.scroll_canvas.itemconfigure(
            self._canvas_window, width=e.width))
        root.bind_all("<MouseWheel>", self._on_wheel)

        header = tk.Frame(self.body, bg=BG)
        header.pack(fill="x", padx=18, pady=(14, 6))
        tk.Label(header, text="Curator Setup", bg=BG, fg=TEXT,
                 font=("Segoe UI", 17, "bold")).pack(anchor="w")
        tk.Label(header, text="One-time setup - about 3 minutes. You only do this once.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", pady=(2, 0))

        # --- step 1: create the Spotify app
        card1, body1 = self._card("1", "Create a Spotify app (free)")
        body1.configure(text=(
            "Curator controls Spotify through a free app that you create once.\n"
            "Open the Spotify developer dashboard, choose Create app, tick Web API, "
            "paste the Redirect URI below, save, then open the app and copy its Client ID."
        ))
        row1 = tk.Frame(card1, bg=PANEL)
        row1.pack(fill="x", pady=(6, 0))
        self._button(row1, "Open Spotify Dashboard",
                     lambda: webbrowser.open(DASHBOARD_URL)).pack(side="left")
        self._button(row1, "Copy Redirect URI", self._copy_redirect).pack(side="left", padx=(6, 0))
        self.step1_status = self._text(row1, "", MUTED)
        self.step1_status.pack(side="left", padx=(10, 0))

        # --- step 2: paste the Client ID
        card2, body2 = self._card("2", "Paste your Client ID")
        body2.configure(text="From your app's page in the dashboard. It is 32 letters and numbers.")
        row2 = tk.Frame(card2, bg=PANEL)
        row2.pack(fill="x", pady=(6, 0))
        self.entry = tk.Entry(
            row2, bg=ENTRY_BG, fg=TEXT, insertbackground=ACCENT, relief="flat",
            highlightthickness=1, highlightbackground=PANEL2, highlightcolor=ACCENT,
            font=("Consolas", 12), width=40,
        )
        self.entry.pack(side="left", ipady=4)
        self.entry.bind("<Return>", lambda _e: self._save_client())
        self.save_btn = self._button(row2, "Save", self._save_client)
        self.save_btn.pack(side="left", padx=(8, 0))
        self.step2_status = tk.Label(card2, text="", bg=PANEL, fg=MUTED,
                                     font=("Segoe UI", 9), anchor="w", justify="left",
                                     wraplength=self.WIDTH - 80)
        self.step2_status.pack(fill="x", pady=(4, 0))

        # --- step 3: sign in
        card3, body3 = self._card("3", "Sign in with Spotify")
        body3.configure(text=(
            "Click Sign in - your browser opens Spotify's approval page. Approve it there; "
            "this window carries on by itself."
        ))
        row3 = tk.Frame(card3, bg=PANEL)
        row3.pack(fill="x", pady=(6, 0))
        self.signin_btn = self._button(row3, "Sign in with Spotify", self._sign_in)
        self.signin_btn.pack(side="left")
        self.step3_status = self._text(row3, "", MUTED)
        self.step3_status.pack(side="left", padx=(10, 0))

        # --- step 4: index the library (optional)
        card4, body4 = self._card("4", "Index your library (recommended, optional)")
        body4.configure(text=(
            "Reads your liked songs, playlists and all-time favourites so Curator finds songs "
            "by name, builds mixes and can undo. Takes about 30 seconds; you can also skip it "
            "and run `py -3 curator.py collect` later."
        ))
        row4 = tk.Frame(card4, bg=PANEL)
        row4.pack(fill="x", pady=(6, 0))
        self.index_btn = self._button(row4, "Index Library", self._index_library)
        self.index_btn.pack(side="left")
        self.step4_status = self._text(row4, "", MUTED)
        self.step4_status.pack(side="left", padx=(10, 0))

        # --- step 5: speech-recognition model (the installer offers the same choice)
        card5, body5 = self._card(
            "5", f"Voice recognition model (recommended: {sc.RECOMMENDED_MODEL})")
        body5.configure(text=(
            "Turns your voice into text on this PC - no account, no cloud. Downloaded "
            "once on first use: the installer is the same size whichever model you "
            "pick."))
        self.model_var = tk.StringVar(value=self._current_model())
        model_row = tk.Frame(card5, bg=PANEL)
        model_row.pack(fill="x", pady=(6, 0))
        self.model_buttons: "dict[str, tk.Radiobutton]" = {}
        for row in sc.SPEECH_MODELS:
            label = (f"{row['name']}   ~{row['size_mb']} MB   {row['speed']}   "
                     f"{row['notes']}")
            if row["recommended"]:
                label += "   (recommended)"
            rb = tk.Radiobutton(
                model_row, text=label, value=row["name"], variable=self.model_var,
                command=self._save_model, bg=PANEL, fg=TEXT, selectcolor=ENTRY_BG,
                activebackground=PANEL, activeforeground=TEXT, highlightthickness=0,
                bd=0, font=("Segoe UI", 8), anchor="w", cursor="hand2", takefocus=0)
            rb.pack(anchor="w")
            self.model_buttons[row["name"]] = rb
        self.step5_status = tk.Label(card5, text="", bg=PANEL, fg=MUTED,
                                     font=("Segoe UI", 9), anchor="w", justify="left",
                                     wraplength=self.WIDTH - 80)
        self.step5_status.pack(fill="x", pady=(4, 0))

        # --- footer buttons (the frame was packed before the cards)
        self._footer = footer
        self._footer_pady = footer_pady
        self._button(footer, "Cancel", self._cancel).pack(side="left")
        self.finish_btn = self._button(
            footer, "Finish & open Curator", self._finish, primary=True)
        self.finish_btn.pack(side="right")

        root.update_idletasks()
        want_height = (self.body.winfo_reqheight() + footer.winfo_reqheight()
                       + sum(footer_pady))
        width = self._win_width = max(self.WIDTH, self.body.winfo_reqwidth())
        try:
            # never taller than the screen: a short display scrolls the cards
            # (mouse wheel) and keeps the footer in view
            height = min(max(520, want_height),
                         max(480, root.winfo_screenheight() - 100))
            x = max(0, (root.winfo_screenwidth() - width) // 2)
            y = max(0, (root.winfo_screenheight() - height) // 3)
            root.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass
        self.entry.focus_set()

    def _on_wheel(self, event) -> None:
        """Scroll the cards when the window is shorter than its content."""
        try:
            if self.scroll_canvas.yview() != (0.0, 1.0):
                self.scroll_canvas.yview_scroll(int(-event.delta / 120), "units")
        except tk.TclError:
            pass

    def _card(self, number: str, title: str) -> "tuple[tk.Frame, tk.Label]":
        frame = tk.Frame(self.body, bg=PANEL, highlightthickness=1,
                         highlightbackground=PANEL2, highlightcolor=PANEL2)
        frame.pack(fill="x", padx=14, pady=5)
        inner = tk.Frame(frame, bg=PANEL)
        inner.pack(fill="x", padx=12, pady=8)
        head = tk.Frame(inner, bg=PANEL)
        head.pack(fill="x")
        tk.Label(head, text=number, bg=ACCENT, fg=BG, font=("Segoe UI", 9, "bold"),
                 width=2).pack(side="left")
        tk.Label(head, text=title, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).pack(side="left", padx=(8, 0))
        body = tk.Label(inner, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                        justify="left", anchor="w", wraplength=self.WIDTH - 76)
        body.pack(fill="x", pady=(4, 0))
        return inner, body

    def _button(self, parent: tk.Misc, text: str, command, *, primary: bool = False) -> tk.Button:
        return tk.Button(
            parent, text=text, command=command, relief="flat", bd=0, cursor="hand2",
            bg=ACCENT if primary else PANEL2, fg=BG if primary else TEXT,
            activebackground=ACCENT2 if primary else ACCENT, activeforeground=BG,
            disabledforeground=MUTED, font=("Segoe UI", 9, "bold" if primary else "normal"),
            padx=12, pady=4, highlightthickness=0, takefocus=0,
        )

    @staticmethod
    def _text(parent: tk.Misc, text: str, colour: str) -> tk.Label:
        return tk.Label(parent, text=text, bg=PANEL, fg=colour, font=("Segoe UI", 9),
                        anchor="w", justify="left")

    def _set_status(self, label: tk.Label, text: str, colour: str) -> None:
        try:
            label.configure(text=text, fg=colour)
        except tk.TclError:
            return
        self._fit_content()

    def _fit_content(self) -> None:
        """Grow the window when a status line makes the cards taller (never shrinks)."""
        try:
            self.root.update_idletasks()      # measure the new status line first
            want = (self.body.winfo_reqheight() + self._footer.winfo_reqheight()
                    + sum(self._footer_pady))
            height = min(max(520, want),
                         max(480, self.root.winfo_screenheight() - 100))
            if height > self.root.winfo_height():
                self.root.geometry(f"{self._win_width}x{height}")
        except (tk.TclError, AttributeError):
            pass

    # ------------------------------------------------------------------ state
    def _current_client(self) -> Optional[str]:
        try:
            return str(sc.load_config().get("client_id") or "").strip() or None
        except sc.SpotifyError:
            return None

    def _current_model(self) -> str:
        """The speech model config.json already names, else the recommended one."""
        name = str((_read_existing().get("local_stt") or {}).get("model") or "")
        return name if sc.speech_model(name) else sc.RECOMMENDED_MODEL

    def _refresh(self) -> None:
        """Enable/disable controls from the live config.json + token state."""
        client = self._current_client()
        logged = _has_token()
        if client:
            if self.entry.get().strip().lower() != client:
                self.entry.delete(0, "end")
                self.entry.insert(0, client)
            self._set_status(self.step2_status, "Client ID saved.", OK)
        self.signin_btn.configure(
            state="disabled" if (logged or self._login_busy) else "normal")
        if logged:
            self._set_status(self.step3_status, "Signed in.", OK)
        self.index_btn.configure(state="disabled" if self._collect_busy else "normal")
        ready = bool(client and logged and not self._login_busy)
        # tk.Button keeps its bg when disabled, so colour the off-state by hand
        self.finish_btn.configure(
            state="normal" if ready else "disabled",
            bg=ACCENT if ready else PANEL2, fg=BG if ready else MUTED,
            activebackground=ACCENT2 if ready else PANEL2)

    # ------------------------------------------------------------------ actions
    def _copy_redirect(self) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(redirect_uri())
        except tk.TclError:
            pass
        self._set_status(self.step1_status, f"Copied {redirect_uri()}", OK)

    def _save_client(self) -> None:
        try:
            save_client_id(self.entry.get())
        except ValueError as exc:
            self._set_status(self.step2_status, str(exc), ERR)
            return
        except OSError as exc:
            self._set_status(self.step2_status, f"Could not write config.json: {exc}", ERR)
            return
        self._refresh()
        self._set_status(self.step2_status, "Saved. Now sign in below (step 3).", OK)
        self.entry.icursor("end")

    def _save_model(self) -> None:
        """Keep the chosen speech-recognition model in config.json."""
        name = self.model_var.get()
        try:
            save_speech_model(name)
        except (ValueError, OSError) as exc:
            self._set_status(self.step5_status, f"Could not save the model: {exc}", ERR)
            return
        row = sc.speech_model(name)
        self._set_status(
            self.step5_status,
            f"Saved: {name}. Downloads once (~{row['size_mb']} MB) the first time "
            f"Curator listens.", OK)

    def _sign_in(self) -> None:
        if self._login_busy:
            return
        try:
            config = sc.load_config()
        except sc.SpotifyError:
            self._set_status(self.step3_status, "Save your Client ID first (step 2).", ERR)
            return
        self._login_busy = True
        self.signin_btn.configure(state="disabled")
        self.finish_btn.configure(state="disabled")
        self._set_status(self.step3_status,
                         "Opening your browser - approve Curator there, then come back here.", ACCENT)

        def work() -> None:
            try:
                code = sc.cmd_login(argparse.Namespace(timeout=300), config)
                if code:
                    raise sc.AuthError("Spotify did not approve the sign-in - try again.")
                name = ""
                try:
                    me = sc.Session(sc.load_config()).request("GET", "/me")
                    name = str(me.get("display_name") or me.get("id") or "")
                except Exception:  # noqa: BLE001 - the display name is a nicety
                    name = ""
                self.results.put(("login", True, name))
            except Exception as exc:  # noqa: BLE001 - show the reason in the window
                self.results.put(("login", False, str(exc)))

        threading.Thread(target=work, daemon=True, name="curator-setup-login").start()

    def _index_library(self) -> None:
        if self._collect_busy:
            return
        try:
            session = sc.Session(sc.load_config())
        except sc.SpotifyError as exc:
            self._set_status(self.step4_status, str(exc), ERR)
            return
        self._collect_busy = True
        self.index_btn.configure(state="disabled")
        self._set_status(self.step4_status, "Reading your library - this can take a minute...", ACCENT)
        out = str(sc.HERE / "snapshots" / "collection.json")

        def report(text: str) -> None:
            # live progress lines ("Liked songs: 502 / 502", "Playlists 12/45 ...")
            self.results.put(("collect_progress", True, text.strip()))

        def work() -> None:
            try:
                rc = sc.cmd_collect(argparse.Namespace(out=out), session, progress=report)
                self.results.put(("collect", rc == 0, ""))
            except Exception as exc:  # noqa: BLE001
                self.results.put(("collect", False, str(exc)))

        threading.Thread(target=work, daemon=True, name="curator-setup-collect").start()

    def _finish(self) -> None:
        if not (self._current_client() and _has_token()):
            return
        self.done = True
        self._cancel()

    def _cancel(self) -> None:
        if self._poll_id is not None:
            try:
                self.root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        try:
            self.root.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ polling
    def _poll(self) -> None:
        """Drain background results on the Tk thread (every 100 ms)."""
        self._poll_id = None
        try:
            while True:
                kind, ok, detail = self.results.get_nowait()
                if kind == "login":
                    self._login_busy = False
                    self._refresh()
                    if ok:
                        text = f"Signed in as {detail}." if detail else "Signed in."
                        self._set_status(self.step3_status, text, OK)
                    else:
                        self._set_status(self.step3_status, f"Sign-in failed: {detail}", ERR)
                elif kind == "collect_progress":
                    self._set_status(self.step4_status, detail, ACCENT)
                elif kind == "collect":
                    self._collect_busy = False
                    self._refresh()
                    if ok:
                        self._set_status(self.step4_status,
                                         "Library indexed. You are ready - click Finish.", OK)
                    else:
                        self._set_status(self.step4_status, f"Could not index: {detail}", ERR)
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self._poll_id = self.root.after(100, self._poll)
        except tk.TclError:
            pass


def run_setup() -> bool:
    """Open the wizard and block until it is finished or closed.

    True when setup completed (config + login are ready and the app can start).
    """
    done = False
    root = tk.Tk()
    try:
        wizard = SetupWizard(root)
        try:
            root.mainloop()
        finally:
            done = wizard.done
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    return done


if __name__ == "__main__":
    import sys

    sys.exit(0 if run_setup() else 1)
