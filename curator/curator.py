#!/usr/bin/env python3
"""curator.py - feedback-driven Spotify playlist editing.

Single file. The edit engine is standard library only; voice needs the few
packages in requirements.txt (local speech recognition), Windows 10+.

What it does
    Reads your playlists, and applies an "edit plan" (JSON) that you and the
    assistant write together from your feedback: drop tracks, drop an artist,
    add tracks, move things around, trim to a length. Every write is previewed
    first, backed up before it happens, and reversible.

What it can't do
    Spotify's Web API cannot edit tracks themselves (audio, title, artwork).
    Only playlists, playlist order, playlist details, and library membership.

Typical use (on Windows, `py -3` always finds the installed Python)
    py -3 curator.py login
    py -3 curator.py playlists
    py -3 curator.py show "[PLAYLIST]"
    py -3 curator.py plan "[PLAYLIST]" --file plan.json
    py -3 curator.py apply "[PLAYLIST]" --file plan.json --yes
    py -3 curator.py undo "[PLAYLIST]" --yes
"""

from __future__ import annotations

import argparse
import base64
import datetime
import difflib
import html
import hashlib
import http.client
import http.server
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import zipfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

API = "https://api.spotify.com/v1"
API_HOST = urllib.parse.urlsplit(API).netloc
POOL_MAX = 4          # kept-alive connections to the API kept for reuse
ACCOUNTS = "https://accounts.spotify.com"

SCOPES = " ".join(
    [
        "playlist-read-private",
        "playlist-read-collaborative",
        "playlist-modify-private",
        "playlist-modify-public",
        "user-read-private",
        # Needed for an all-time picture: saved library (with save dates) and
        # Spotify's own long-term affinity ranking.
        "user-library-read",
        "user-top-read",
        # Playback control + liking: needed for play/pause/skip/volume/like.
        "user-read-playback-state",
        "user-modify-playback-state",
        "user-library-modify",
    ]
)

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
TOKEN_PATH = HERE / ".curator_token.json"
# Where the token lived before the app was renamed to Curator; load_token() moves it.
LEGACY_TOKEN_PATH = HERE / ".spotify_token.json"
BACKUP_DIR = HERE / "backups"

DEFAULT_PORT = 8888
# Hands-free activation phrases (Settings -> Activation Phrases; config.json
# "wake_phrases"). Up to three; an install with no setting uses the built-in pair.
DEFAULT_WAKE_PHRASES = ("system command", "hey spotify")
MAX_WAKE_PHRASES = 3
MAX_ITEMS_PER_WRITE = 100  # Spotify caps playlist writes at 100 URIs per request
SEARCH_LIMIT = 10  # Spotify reduced the /search limit maximum from 50 to 10

# Local speech-recognition models Curator offers (faster-whisper, CPU-only,
# English). One table for the Setup panel, the first-run wizard and the docs.
# size_mb = the one-time download from Hugging Face on first use (measured
# 2026-12: 74.5 / 140.9 / 463.6 MB). The models are NOT bundled in the
# installer, so the installer is the same size whichever one is chosen.
SPEECH_MODELS = (
    {"name": "tiny.en", "size_mb": 75, "speed": "fastest (~0.3 s)",
     "notes": "the default - best fit for short commands", "recommended": True},
    {"name": "base.en", "size_mb": 140, "speed": "~2x slower",
     "notes": "copes better with noise and names", "recommended": False},
    {"name": "small.en", "size_mb": 465, "speed": "~4x slower",
     "notes": "most accurate, heavy for a short command", "recommended": False},
)
RECOMMENDED_MODEL = next(m["name"] for m in SPEECH_MODELS if m["recommended"])


def speech_model(name: str) -> Optional[dict]:
    """The SPEECH_MODELS row for `name`, or None for an unknown model."""
    return next((m for m in SPEECH_MODELS if m["name"] == name), None)


def speech_model_lines() -> list[str]:
    """One readable line per model (name, download size, speed, notes).

    The text the Setup panel, the first-run wizard and the installer all show,
    so the sizes and the recommendation can never drift apart.
    """
    width = max(len(m["name"]) for m in SPEECH_MODELS)
    lines = []
    for m in SPEECH_MODELS:
        line = (f"{m['name']:<{width}}   ~{m['size_mb']} MB   {m['speed']}   "
                f"{m['notes']}")
        if m["recommended"]:
            line += "   <- RECOMMENDED"
        lines.append(line)
    return lines


# --------------------------------------------------------------------------- #
# Style: semantic colours + block-letter banners
# --------------------------------------------------------------------------- #

USE_COLOR = os.environ.get("CURATOR_COLOR") == "1" or (
    sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
)

# semantic palette (dark terminal friendly)
C_ACCENT = "\033[38;5;45m"    # cyan - headings, arrows
C_OK = "\033[38;5;40m"        # green - success
C_ERR = "\033[38;5;203m"      # red - failures
C_WARN = "\033[38;5;214m"     # amber - warnings
C_MUTED = "\033[38;5;244m"    # grey - labels, hints
C_VALUE = "\033[38;5;255m"    # white - values
C_BOLD = "\033[1m"
C_RESET = "\033[0m"


def _c(text: str, code: str) -> str:
    return f"{code}{text}{C_RESET}" if USE_COLOR else text


def accent(text: str) -> str:
    return _c(text, C_ACCENT)


def ok(text: str) -> str:
    return _c(text, C_OK)


def err(text: str) -> str:
    return _c(text, C_ERR)


def warn(text: str) -> str:
    return _c(text, C_WARN)


def muted(text: str) -> str:
    return _c(text, C_MUTED)


def value(text: str) -> str:
    return _c(text, C_VALUE)


# legacy names kept so older call sites stay consistent
purple = accent
dim = muted


def rule(width: int = 40) -> str:
    return _c("─" * width, C_MUTED)


def say_title(text: str, subtitle: str = "") -> None:
    """Compact header: accent dot, lowercase title, optional status chip, thin rule."""
    print()
    line = f"  {accent('●')}  {_c(text.lower(), C_BOLD + C_VALUE)}"
    if subtitle:
        line += f"   {muted('·')}  {muted(subtitle)}"
    print(line)
    print(f"  {rule()}")


def status(dot: str, label: str, note: str = "", paint=None) -> None:
    """One compact status line, e.g. '○ paused  mic off'."""
    shown = (paint or value)(label)
    tail = f"   {muted(note)}" if note else ""
    print(f"  {muted(dot)}  {shown}{tail}")


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class SpotifyError(Exception):
    """API or transport level failure."""

    def __init__(self, message: str, status: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status = status
        self.payload = payload


class AuthError(SpotifyError):
    """Needs (re-)authentication."""


class PlanError(Exception):
    """The edit plan is wrong, ambiguous, or unsafe to apply."""


# --------------------------------------------------------------------------- #
# Config + tokens
# --------------------------------------------------------------------------- #


#: Hold-key choices for push-to-talk: key -> (virtual key, extended?, label)
HOLD_KEYS = {
    "numpad_enter": (0x0D, True, "Numpad Enter"),
    "right_ctrl": (0xA3, None, "Right Ctrl"),
    "f9": (0x78, None, "F9"),
    "insert": (0x2D, None, "Insert"),
    "scroll_lock": (0x91, None, "Scroll Lock"),
}


def list_input_devices() -> "list[tuple[int, str]]":
    """(index, name) for every Windows capture device - for the settings list."""
    import ctypes  # noqa: PLC0415 - only needed here
    from ctypes import wintypes  # noqa: PLC0415

    class WAVEINCAPSW(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD),
                    ("vDriverVersion", wintypes.DWORD), ("szPname", wintypes.WCHAR * 32),
                    ("dwFormats", wintypes.DWORD), ("wChannels", wintypes.WORD),
                    ("wReserved1", wintypes.WORD)]

    try:
        winmm = ctypes.windll.winmm
        devices = []
        for index in range(int(winmm.waveInGetNumDevs())):
            caps = WAVEINCAPSW()
            if winmm.waveInGetDevCapsW(index, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                devices.append((index, caps.szPname.strip() or f"Device {index}"))
            else:
                devices.append((index, f"Device {index}"))
        return devices
    except Exception:  # noqa: BLE001 - no audio stack, no list
        return []


def save_config(data: dict) -> None:
    """Write config.json back (the settings panel owns this file)."""
    CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_config() -> dict:
    # CURATOR_CLIENT_ID is the documented name; the old SPOTIFY_CLIENT_ID still works.
    client_id = (os.environ.get("CURATOR_CLIENT_ID")
                 or os.environ.get("SPOTIFY_CLIENT_ID") or "").strip()
    config: dict = {}
    if CONFIG_PATH.exists():
        try:
            # utf-8-sig: tolerate a byte-order mark, which some editors write
            config = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise SpotifyError(f"{CONFIG_PATH.name} is not valid JSON: {exc}") from exc
    if client_id:
        config["client_id"] = client_id
    client_id = str(config.get("client_id") or "").strip()
    if not client_id or client_id.lower().startswith("paste"):
        raise SpotifyError(
            "No Spotify Client ID configured.\n"
            f"  Put it in {CONFIG_PATH} as {{\"client_id\": \"...\"}}\n"
            "  or set the CURATOR_CLIENT_ID environment variable."
        )
    config["client_id"] = client_id
    config.setdefault("redirect_port", DEFAULT_PORT)
    # Every playlist this tool creates carries a note at the start of its description.
    config.setdefault("description_prefix", "Another banger...")
    # Kept so older configs that only set a title prefix do not start tagging names.
    config.setdefault("name_prefix", "")
    # Hands-free activation phrases (up to three); validated and installed now.
    config["wake_phrases"] = set_wake_phrases(config.get("wake_phrases"))
    return config


def _dpapi_seal(protect: bool, raw: bytes) -> Optional[bytes]:
    """Seal or open bytes for the signed-in Windows user with DPAPI.

    The token file is encrypted at rest with a key Windows derives for the
    current user account, so a copied file is useless elsewhere and no key
    has to live next to it. Returns None when DPAPI is unavailable or refuses
    (never raises), so callers can fall back or report a clear error.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(raw, len(raw))
        src = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = _Blob()
        crypt32 = ctypes.windll.crypt32
        args = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        if protect:
            crypt32.CryptProtectData.argtypes = args
            ok_ = crypt32.CryptProtectData(
                ctypes.byref(src), ctypes.c_wchar_p("Curator login token"),
                None, None, None, 0x1, ctypes.byref(out))   # 0x1 = UI_FORBIDDEN
        else:
            crypt32.CryptUnprotectData.argtypes = args
            ok_ = crypt32.CryptUnprotectData(
                ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out))
        if not ok_:
            return None
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)
    except Exception:  # noqa: BLE001 - any ctypes surprise falls back cleanly
        return None


def save_token(token: dict) -> None:
    """Store the OAuth token encrypted at rest for this Windows user (DPAPI)."""
    raw = json.dumps(token).encode("utf-8")
    sealed = _dpapi_seal(True, raw)
    if sealed is not None:
        payload = {"dpapi": base64.b64encode(sealed).decode("ascii")}
    else:  # non-Windows fallback: the app is Windows-only, tests may hit this
        payload = token
    TOKEN_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:  # best effort on Windows; keeps the file private where supported
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass


def load_token() -> dict:
    path = TOKEN_PATH
    if not path.exists() and LEGACY_TOKEN_PATH.exists():
        try:
            LEGACY_TOKEN_PATH.replace(TOKEN_PATH)   # migrate a pre-rename install
        except OSError:
            path = LEGACY_TOKEN_PATH                # rename failed: still read it
    if not path.exists():
        raise AuthError("Not logged in yet. Run:  py -3 curator.py login")
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AuthError(
            "Saved token file is unreadable. Run:  py -3 curator.py logout  then log in again."
        ) from exc
    token = stored
    if isinstance(stored, dict) and "dpapi" in stored and "refresh_token" not in stored:
        try:
            blob = base64.b64decode(str(stored["dpapi"]))
        except (ValueError, TypeError):
            blob = b""
        raw = _dpapi_seal(False, blob) if blob else None
        if raw is None:
            raise AuthError(
                "Saved token could not be decrypted: it is encrypted for the Windows "
                "user who logged in. Log in again:  py -3 curator.py login"
            )
        try:
            token = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AuthError(
                "Saved token file is unreadable. Run:  py -3 curator.py logout  then log in again."
            ) from exc
    elif isinstance(stored, dict) and path == TOKEN_PATH:
        # A token file from an older build is plain text: seal it in place so
        # nothing usable sits in the clear on disk after this read.
        try:
            save_token(stored)
        except OSError:
            pass
    if not isinstance(token, dict) or not token.get("refresh_token"):
        raise AuthError("Saved token has no refresh token. Run:  py -3 curator.py login")
    return token


# --------------------------------------------------------------------------- #
# PKCE login
# --------------------------------------------------------------------------- #


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _make_server(handler: type, preferred_port: int) -> tuple[http.server.HTTPServer, int]:
    last_error: Optional[Exception] = None
    for port in range(preferred_port, preferred_port + 10):
        try:
            httpd = http.server.HTTPServer(("127.0.0.1", port), handler)
            httpd.timeout = 1.0
            return httpd, port
        except OSError as exc:  # port busy, try the next one
            last_error = exc
    raise SpotifyError(f"Could not bind a local port near {preferred_port}: {last_error}")


def _token_request(form: dict) -> dict:
    """POST to the accounts token endpoint (public client, PKCE: no secret)."""
    body = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(
        f"{ACCOUNTS}/api/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        error = str(payload.get("error") or "")
        description = str(payload.get("error_description") or payload.get("error") or raw)
        if error == "invalid_grant":
            raise AuthError(
                "Spotify rejected the stored authorization (invalid_grant).\n"
                "Refresh tokens expire 180 days after you approve access. Log in again:\n"
                "  py -3 curator.py login",
                status=exc.code,
                payload=payload,
            ) from exc
        if error == "invalid_client":
            raise AuthError(
                f"Spotify rejected the Client ID (invalid_client): {description}",
                status=exc.code,
                payload=payload,
            ) from exc
        raise SpotifyError(f"Token request failed ({exc.code}): {description}", exc.code, payload) from exc
    except urllib.error.URLError as exc:
        raise SpotifyError(f"Could not reach Spotify: {exc.reason}") from exc


def cmd_login(args: argparse.Namespace, config: dict) -> int:
    client_id = config["client_id"]
    verifier = _b64url(secrets.token_bytes(64))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    state = _b64url(secrets.token_bytes(16))

    captured: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - required name
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            captured.update({k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()})
            html = (
                "<!doctype html><meta charset='utf-8'><title>Curator</title>"
                "<body style='font-family:Segoe UI,sans-serif;padding:3rem;max-width:34rem'>"
                "<h2>Authorized</h2><p>You can close this tab and return to the terminal.</p>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *a: Any) -> None:  # silence request logging
            return

    httpd, port = _make_server(Handler, int(config.get("redirect_port", DEFAULT_PORT)))
    redirect_uri = f"http://127.0.0.1:{port}/callback"

    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "show_dialog": "true",
        }
    )
    url = f"{ACCOUNTS}/authorize?{query}"

    print("Opening Spotify's consent screen in your browser.")
    print(f"  redirect URI used: {redirect_uri}")
    if port != int(config.get("redirect_port", DEFAULT_PORT)):
        print(f"  (port {config.get('redirect_port')} was busy; PKCE allows any loopback port)")
    print("\nIf nothing opens, paste this into a browser:\n")
    print(url)
    print()
    sys.stdout.flush()
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - browser opening is best effort
        pass

    print(f"Waiting for approval (up to {args.timeout}s)…")
    sys.stdout.flush()
    deadline = time.time() + args.timeout
    try:
        while not captured and time.time() < deadline:
            httpd.handle_request()
    finally:
        httpd.server_close()

    if not captured:
        raise AuthError("Timed out waiting for the browser callback. Try again with: login")
    if captured.get("error"):
        raise AuthError(f"Spotify returned an error: {captured.get('error')}")
    if captured.get("state") != state:
        raise AuthError("State mismatch on callback — aborting (possible CSRF). Try login again.")
    code = captured.get("code")
    if not code:
        raise AuthError("Callback had no authorization code. Try login again.")

    token = _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        }
    )
    token["obtained_at"] = int(time.time())
    token["expires_at"] = int(time.time()) + int(token.get("expires_in", 3600))
    save_token(token)

    print("\nLogged in.")
    if token.get("scope"):
        print(f"  granted scopes: {token['scope']}")
    print(f"  token saved to {TOKEN_PATH.name}")
    return _print_me(Session(config, token))


SPOTIFY_WEB = "https://open.spotify.com"


def spotify_web_url(uri: str) -> str:
    """The open.spotify.com page for a Spotify URI - the link back to the content."""
    parts = str(uri or "").split(":")
    if (len(parts) == 3 and parts[0] == "spotify" and parts[2]
            and parts[1] in ("track", "album", "playlist", "artist", "episode", "show")):
        return f"{SPOTIFY_WEB}/{parts[1]}/{parts[2]}"
    return ""


def cmd_logout(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Disconnect: delete the stored login token so Curator cannot reach the account."""
    removed: list[str] = []
    for path in (TOKEN_PATH, LEGACY_TOKEN_PATH):
        if not path.exists():
            continue
        try:
            path.unlink()
            removed.append(path.name)
        except OSError as exc:
            print(f"  {err('✗')} could not delete {value(path.name)}: {exc}")
            return 1
    if removed:
        print(f"  {ok('✓')} signed out - deleted {value(', '.join(removed))}")
    else:
        print("  no stored login token - Curator has no access to disconnect")
    print(f"  {muted('Revoke the app in your Spotify account as well:')} "
          f"{value('https://www.spotify.com/account/apps/')}")
    print(f"  {muted('Delete everything Curator keeps on this PC too:')} "
          f"{value('py -3 curator.py erase')}")
    return 0


def _erase_targets(include_all: bool) -> list[Path]:
    """Files Curator created on this PC: login token, library/play logs, backups.

    --all also removes the two settings files (config.json, appearance.json).
    """
    targets = [TOKEN_PATH, LEGACY_TOKEN_PATH, HERE / "snapshots", BACKUP_DIR]
    if include_all:
        targets += [CONFIG_PATH, HERE / "appearance.json"]
    return targets


def cmd_erase(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Delete every file Curator stored on this PC (disconnect + wipe local data)."""
    include_all = bool(getattr(args, "all", False))
    targets = [p for p in _erase_targets(include_all) if p.exists()]
    if not targets:
        print("  nothing stored - Curator has no local data to delete")
        return 0
    print("  this deletes:")
    for path in targets:
        if path.is_dir():
            count = sum(1 for item in path.rglob("*") if item.is_file())
            print(f"    {value(path.name + '/')}  {muted(f'({count} files)')}")
        else:
            print(f"    {value(path.name)}")
    if not include_all:
        print(f"  {muted('kept: config.json, appearance.json (add --all to delete them too)')}")
    if not getattr(args, "yes", False) and not _confirm("  Delete all of it?"):
        print("  cancelled - nothing was deleted")
        return 0
    failures: list[str] = []
    for path in targets:
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as exc:
            failures.append(f"{path.name}: {exc}")
    if failures:
        print(f"  {err('✗')} some items could not be deleted (is Curator still running?):")
        for line in failures:
            print(f"    {line}")
        return 1
    print(f"  {ok('✓')} deleted {len(targets)} items - login token and stored data are gone")
    return 0


# --------------------------------------------------------------------------- #
# Session / HTTP
# --------------------------------------------------------------------------- #


class Session:
    def __init__(self, config: dict, token: Optional[dict] = None):
        self.config = config
        self.token = token or load_token()
        self.quota_until = 0.0      # monotonic: a long 429 lock - send nothing until then
        self._token_lock = threading.Lock()   # one refresh at a time (poller + worker)
        self._pool: list = []                 # idle kept-alive HTTPSConnections to API_HOST
        self._pool_lock = threading.Lock()
        # Client-side pacing: parallel paging must never burst past Spotify's
        # rate limit. A 6-worker, un-paced index run tripped QUOTA_EXCEEDED
        # (library endpoints locked ~24 h). One request start per 0.2 s keeps
        # the whole process at <= 5 requests/s, and normal use never waits.
        self._pace_lock = threading.Lock()
        self._next_slot = 0.0

    # -- tokens ------------------------------------------------------------
    def access_token(self) -> str:
        if time.time() > float(self.token.get("expires_at", 0)) - 60:
            with self._token_lock:
                # another thread may have refreshed while we waited for the lock
                if time.time() > float(self.token.get("expires_at", 0)) - 60:
                    self.refresh()
        return self.token["access_token"]

    def refresh(self) -> None:
        token = _token_request(
            {
                "grant_type": "refresh_token",
                "refresh_token": self.token["refresh_token"],
                "client_id": self.config["client_id"],
            }
        )
        # Spotify may rotate the refresh token; always store what came back.
        self.token["access_token"] = token["access_token"]
        self.token["expires_at"] = int(time.time()) + int(token.get("expires_in", 3600))
        if token.get("refresh_token"):
            self.token["refresh_token"] = token["refresh_token"]
        if token.get("scope"):
            self.token["scope"] = token["scope"]
        save_token(self.token)

    # -- requests ----------------------------------------------------------
    def request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        body: Optional[dict] = None,
        _retry_auth: bool = True,
    ) -> dict:
        url = path if path.startswith("http") else f"{API}{path}"
        if params:
            url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params)}"
        remaining = self.quota_until - time.monotonic()
        if remaining > 0:
            # Spotify's quota lock lasts hours; sending anyway only extends it
            raise SpotifyError(self._quota_message(remaining), 429, None)
        with self._pace_lock:
            now = time.monotonic()
            slot = max(now, self._next_slot)
            self._next_slot = slot + MIN_REQUEST_INTERVAL
        if slot > now:
            time.sleep(slot - now)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Authorization": f"Bearer {self.access_token()}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"

        for attempt in range(4):
            try:
                status, resp_headers, raw = self._send(method, url, headers, data)
            except socket.gaierror as exc:
                # A DNS failure means there is no connection at all: retrying
                # only delays the error. Spotify still plays downloaded songs
                # offline; Curator just cannot reach its API until it is back.
                raise SpotifyError(f"Network error talking to Spotify: {exc}") from exc
            except (OSError, http.client.HTTPException) as exc:
                if attempt >= 2:
                    raise SpotifyError(f"Network error talking to Spotify: {exc}") from exc
                time.sleep(1 + attempt)
                continue

            if status < 400:
                if not raw:
                    return {}
                try:
                    return json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    # Player endpoints can answer 2xx with a plain-text body.
                    return {"_raw": raw.decode("utf-8", "replace")[:200]}

            payload = _parse_error(raw)
            if status == 401 and _retry_auth:
                self.refresh()
                return self.request(method, path, params, body, _retry_auth=False)
            if status == 429:
                wait = _retry_after(resp_headers)
                # Only a small blip is worth sleeping through, once. Anything
                # longer is treated as a lock so a voice command fails fast with
                # the wait time instead of hanging in a retry loop (up to ~2 min
                # with the old 30 s threshold x4 attempts).
                if wait > QUOTA_RIDE_OUT or attempt >= 1:
                    self.quota_until = time.monotonic() + wait
                    raise SpotifyError(self._quota_message(wait), 429, payload)
                print(f"  rate limited; waiting {wait}s…", file=sys.stderr)
                time.sleep(wait)
                continue
            if 500 <= status < 600 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raise SpotifyError(_format_api_error(method, path, status, payload), status, payload)
        raise SpotifyError(f"{method} {path} kept failing after retries")

    def _send(self, method: str, url: str, headers: dict, data: Optional[bytes]):
        """One HTTP call -> (status, headers, body), reusing kept-alive sockets.

        urllib opens a fresh TCP+TLS connection for every call (~200 ms here);
        one pooled HTTPSConnection cuts that to ~65 ms per API call.
        """
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != API_HOST:
            # Not the Spotify API: plain urllib, same behaviour as before.
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                    return resp.status, resp.headers, resp.read()
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers, exc.read()

        target = parts.path + (f"?{parts.query}" if parts.query else "")
        for attempt in range(2):
            conn, reused = self._pool_get()
            try:
                conn.request(method, target, body=data, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                status, resp_headers = resp.status, resp.headers
                closed = resp.will_close or (resp.getheader("Connection") or "").lower() == "close"
            except (OSError, http.client.HTTPException):
                _close_quietly(conn)
                if reused and attempt == 0:
                    continue    # stale kept-alive socket: retry once on a fresh one
                raise
            if closed:
                _close_quietly(conn)
            else:
                self._pool_put(conn)
            return status, resp_headers, raw
        raise SpotifyError(f"{method} {url} kept failing")

    def _pool_get(self):
        with self._pool_lock:
            if self._pool:
                return self._pool.pop(), True
        return http.client.HTTPSConnection(API_HOST, timeout=REQUEST_TIMEOUT), False

    def _pool_put(self, conn) -> None:
        with self._pool_lock:
            if len(self._pool) < POOL_MAX:
                self._pool.append(conn)
                return
        _close_quietly(conn)

    def _quota_message(self, seconds: float) -> str:
        return f"Spotify rate limit: too many requests - try again in {_wait_text(seconds)}"


def _close_quietly(conn) -> None:
    try:
        conn.close()
    except Exception:  # noqa: BLE001
        pass


def _parse_error(raw: bytes) -> Any:
    text = raw.decode("utf-8", "replace") if raw else ""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}


QUOTA_RIDE_OUT = 5    # s: a longer 429 wait is a lock (fail fast), not a blip
REQUEST_TIMEOUT = 10  # s per API call: normal calls take ~0.3 s, offline errors land fast


def _retry_after(exc_or_headers: Any) -> int:
    """Seconds the server asked us to wait (Retry-After), not clamped to 15.

    Accepts an HTTPError or a response headers mapping. Spotify's quota lock
    answers with hours (e.g. 26832 s). The old 15 s clamp retried inside the
    lock forever, so every command sat in a retry loop.
    """
    try:
        headers = getattr(exc_or_headers, "headers", exc_or_headers)
        return max(1, min(int(headers.get("Retry-After") or 1), 24 * 3600))
    except (TypeError, ValueError, AttributeError):
        return 2


def _wait_text(seconds: float) -> str:
    """'45 s' / '12 min' / '7 h 27 min' - how long a Spotify lock still lasts."""
    seconds = int(max(1, round(seconds)))
    if seconds < 90:
        return f"{seconds} s"
    minutes = (seconds + 30) // 60
    if minutes < 90:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def _format_api_error(method: str, path: str, code: int, payload: Any) -> str:
    detail = ""
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or err)
        elif err:
            detail = str(err)
    if path.startswith("/me/player"):
        hints = {
            403: "Spotify refused the player command: it needs Premium, an active device, and something already loaded.",
            404: "No active device. Start playback in the Spotify app first.",
        }
    elif path.startswith("/me/library"):
        hints = {403: "Saving to your library needs the user-library-modify scope (re-run login)."}
    else:
        hints = {
            400: "The request was rejected — usually a bad ID or an item that can't be in a playlist.",
            403: "Not allowed. You can only edit playlists you own or collaborate on, and the app needs the modify scopes.",
            404: "Not found. Playlist IDs can't be read if you don't own or collaborate on them, and Spotify's own editorial playlists always 404.",
        }
    hint = hints.get(code, "")
    parts = [f"{method} {path} failed with {code}"]
    if detail:
        parts.append(detail)
    if hint:
        parts.append(hint)
    return " — ".join(parts)


# --------------------------------------------------------------------------- #
# Track model
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class Track:
    index: int
    uri: str
    id: Optional[str]
    title: str
    artists: str
    album: str
    duration_ms: int
    is_local: bool = False
    album_uri: str = ""       # spotify:album:... - the context a track plays inside
    track_number: int = 0     # 1-based position on that album

    @property
    def label(self) -> str:
        if self.artists:
            return f"{self.title} — {self.artists}"
        return self.title

    @property
    def addable(self) -> bool:
        """Can this item be written back to a playlist via the API?"""
        return bool(self.uri) and self.uri.startswith(("spotify:track:", "spotify:episode:"))

    @property
    def duration(self) -> str:
        seconds = self.duration_ms // 1000
        return f"{seconds // 60}:{seconds % 60:02d}"


def track_from_api(item: dict, index: int = 0) -> Track:
    album = item.get("album") or {}
    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
    return Track(
        index=index,
        uri=item.get("uri") or "",
        id=item.get("id"),
        title=item.get("name") or "(untitled)",
        artists=artists,
        album=album.get("name") or "",
        duration_ms=int(item.get("duration_ms") or 0),
        is_local=bool(item.get("is_local")),
        album_uri=album.get("uri") or "",
        track_number=int(item.get("track_number") or 0),
    )


def total_minutes(tracks: Iterable[Track]) -> str:
    ms = sum(t.duration_ms for t in tracks)
    return f"{ms / 60000:.0f} min" if ms else "0 min"


def reindex(tracks: list[Track]) -> list[Track]:
    for i, track in enumerate(tracks, 1):
        track.index = i
    return tracks


# --------------------------------------------------------------------------- #
# Reading Spotify
# --------------------------------------------------------------------------- #


def _print_me(session: Session) -> int:
    me = session.request("GET", "/me")
    product = me.get("product")
    print(f"  user:    {me.get('display_name') or me.get('id')} ({me.get('id')})")
    if product or me.get("country"):
        print(f"  region:  {me.get('country') or '?'}   plan: {product or '?'}")
    else:
        # Newer API tiers drop plan and country from /me entirely.
        print("  plan:    not reported by this API tier")
    if product and str(product).lower() != "premium":
        print(
            "  note: apps in Spotify's Personal tier require the app owner to have Premium.",
            file=sys.stderr,
        )
    return 0


def cmd_me(args: argparse.Namespace, session: Session) -> int:
    return _print_me(session)


def list_playlists(session: Session, limit: Optional[int] = None) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while True:
        page = session.request("GET", "/me/playlists", params={"limit": 50, "offset": offset})
        batch = [p for p in (page.get("items") or []) if p]
        out.extend(batch)
        offset += len(batch)
        if not batch or offset >= int(page.get("total") or 0):
            break
        if limit and len(out) >= limit:
            break
    return out[:limit] if limit else out


def _playlist_count(playlist: dict) -> Optional[int]:
    for key in ("items", "tracks"):
        block = playlist.get(key)
        if isinstance(block, dict) and block.get("total") is not None:
            return int(block["total"])
    return None


def cmd_playlists(args: argparse.Namespace, session: Session) -> int:
    playlists = list_playlists(session, args.limit)
    if not playlists:
        print("No playlists visible to this app.")
        return 0
    print(f"{'#':>3}  {'tracks':>6}  {'id':<24}  name")
    for i, pl in enumerate(playlists, 1):
        count = _playlist_count(pl)
        owner = (pl.get("owner") or {}).get("id")
        suffix = "" if owner == "me" else ""
        print(f"{i:>3}  {count if count is not None else '?':>6}  {pl.get('id', ''):<24}  {pl.get('name', '(untitled)')}{suffix}")
    print("\nUse the id, the full spotify:playlist: URI, the open.spotify.com URL, or a name.")
    return 0


def resolve_playlist(session: Session, spec: str) -> str:
    raw = spec.strip()
    if not raw:
        raise PlanError("empty playlist reference")
    if raw.startswith("spotify:playlist:"):
        return raw.split(":")[-1]
    if "open.spotify.com/playlist/" in raw:
        return raw.split("/playlist/")[1].split("?")[0].split("&")[0]
    if re.fullmatch(r"[0-9A-Za-z]{22}", raw):
        return raw

    playlists = list_playlists(session)
    needle = raw.casefold()
    exact = [p for p in playlists if str(p.get("name", "")).casefold() == needle]
    partial = [p for p in playlists if needle in str(p.get("name", "")).casefold()]
    for label, hits in (("exact name", exact), ("partial name", partial)):
        if len(hits) == 1:
            return str(hits[0]["id"])
        if len(hits) > 1:
            lines = "\n".join(
                f"  {p.get('id')}  {p.get('name')}" for p in hits[:10]
            )
            raise PlanError(f"{label} {raw!r} matches {len(hits)} playlists:\n{lines}\nUse the playlist id instead.")
    raise PlanError(f"No playlist matched {raw!r}. Run:  py -3 curator.py playlists")


def fetch_playlist(session: Session, playlist_id: str) -> tuple[dict, list[Track]]:
    meta = session.request("GET", f"/playlists/{playlist_id}")
    entries: list[dict] = []
    offset = 0
    while True:
        page = session.request(
            "GET",
            f"/playlists/{playlist_id}/items",
            params={"limit": 50, "offset": offset},
        )
        batch = page.get("items") or []
        entries.extend(batch)
        offset += len(batch)
        if not batch or offset >= int(page.get("total") or 0):
            break

    tracks: list[Track] = []
    for i, entry in enumerate(entries, 1):
        obj = entry.get("item") or entry.get("track") or {}
        track = track_from_api(obj or {}, i)
        track.is_local = bool(entry.get("is_local")) or track.is_local
        tracks.append(track)
    return meta, tracks


def _playlist_header(meta: dict, tracks: list[Track]) -> str:
    owner = (meta.get("owner") or {}).get("display_name") or (meta.get("owner") or {}).get("id") or "?"
    visibility = "public" if meta.get("public") else "private"
    collaborative = " · collaborative" if meta.get("collaborative") else ""
    return (
        f"{meta.get('name', '(untitled)')}\n"
        f"  by {owner} · {visibility}{collaborative} · "
        f"{len(tracks)} tracks · {total_minutes(tracks)} · id {meta.get('id', '')}"
    )


def print_tracks(tracks: list[Track], start: int = 1) -> None:
    for track in tracks:
        number = f"{track.index:>3}." if track.index else f"{start:>3}."
        flags = []
        if track.is_local:
            flags.append("local")
        if not track.addable:
            flags.append("not addable back")
        flag_text = f"   [{', '.join(flags)}]" if flags else ""
        print(f"{number} {track.label}  [{track.duration}]{flag_text}")


def cmd_show(args: argparse.Namespace, session: Session) -> int:
    playlist_id = resolve_playlist(session, args.playlist)
    meta, tracks = fetch_playlist(session, playlist_id)
    print(_playlist_header(meta, tracks))
    if meta.get("description"):
        print(f"  {html.unescape(meta['description'])}")
    print()
    print_tracks(tracks)
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "playlist": {
                        "id": meta.get("id"),
                        "name": meta.get("name"),
                        "description": meta.get("description"),
                        "public": meta.get("public"),
                    },
                    "tracks": [
                        {
                            "index": t.index,
                            "uri": t.uri,
                            "id": t.id,
                            "title": t.title,
                            "artists": t.artists,
                            "album": t.album,
                            "duration_ms": t.duration_ms,
                            "is_local": t.is_local,
                        }
                        for t in tracks
                    ],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nWrote {out}")
    return 0


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).casefold()).strip()


def _variants(track: Track) -> set[str]:
    title, artists = _norm(track.title), _norm(track.artists)
    return {
        _norm(track.label),
        f"{artists} {title}".strip(),
        f"{title} {artists}".strip(),
        title,
        _norm(track.album),
    }


def score_match(spec: str, track: Track) -> int:
    query = _norm(spec)
    if not query:
        return 0
    variants = {v for v in _variants(track) if v}
    if query in variants:
        return 3
    if any(v.startswith(query) for v in variants):
        return 2
    if any(query in v for v in variants):
        return 2
    tokens = set(query.split())
    if tokens and tokens <= set(_norm(track.label).split()):
        return 1
    return 0


def search_track(session: Session, query: str) -> Track:
    page = session.request(
        "GET", "/search", params={"q": query, "type": "track", "limit": SEARCH_LIMIT}
    )
    items = ((page.get("tracks") or {}).get("items")) or []
    candidates = [track_from_api(item) for item in items if item.get("uri")]
    if not candidates:
        raise PlanError(f"No search results for {query!r}")
    scored = sorted(
        ((score_match(query, track), track) for track in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    best_score, best = scored[0]
    if best_score == 0:
        # No textual overlap at all: trust Spotify's own relevance ranking.
        best = candidates[0]
    return best


def cmd_search(args: argparse.Namespace, session: Session) -> int:
    page = session.request(
        "GET", "/search", params={"q": args.query, "type": "track", "limit": SEARCH_LIMIT}
    )
    items = ((page.get("tracks") or {}).get("items")) or []
    if not items:
        print("No results.")
        return 0
    for i, item in enumerate(items, 1):
        track = track_from_api(item)
        print(f"{i:>2}. {track.label}  [{track.duration}]  {track.uri}")
    return 0


# --------------------------------------------------------------------------- #
# Edit plans
# --------------------------------------------------------------------------- #


def resolve_spec(
    spec: Any,
    tracks: list[Track],
    *,
    want_all: bool = False,
    context: str = "track",
) -> list[Track]:
    """Turn one reference into the track(s) it points at.

    Accepted forms: spotify:track:… · #12 or 12 (1-based index) · id:TRACKID ·
    free text like "artist - title" or just a title.
    """
    raw = str(spec or "").strip()
    if not raw:
        raise PlanError(f"empty {context} reference")

    if raw.startswith("spotify:"):
        found = [t for t in tracks if t.uri == raw]
        how = raw
    elif re.fullmatch(r"#?\d+", raw):
        n = int(raw.lstrip("#"))
        if not 1 <= n <= len(tracks):
            raise PlanError(f"{context} #{n} is out of range (playlist has {len(tracks)} items)")
        return [tracks[n - 1]]
    elif raw.casefold().startswith("id:"):
        target = raw[3:].strip()
        found = [t for t in tracks if t.id == target]
        how = f"id {target}"
    else:
        scored = [(score_match(raw, t), t) for t in tracks]
        best = max((s for s, _ in scored), default=0)
        if best <= 0:
            raise PlanError(f"No {context} matched {raw!r}")
        threshold = 2 if want_all else best
        found = [t for s, t in scored if s >= threshold]
        how = f"{raw!r}"

    found = [t for t in found if t is not None]
    if not found:
        raise PlanError(f"No {context} matched {how}")
    if len(found) > 1 and not want_all:
        lines = "\n".join(f"  #{t.index} {t.label}" for t in found[:8])
        more = f"\n  …and {len(found) - 8} more" if len(found) > 8 else ""
        raise PlanError(
            f"{how} is ambiguous — {len(found)} matches:\n{lines}{more}\n"
            'Refine it, or set "all": true to act on every match.'
        )
    return found


SearchFn = Callable[[str], Track]


def apply_ops(
    tracks: list[Track], ops: list[dict], search: SearchFn, log: list[str]
) -> list[Track]:
    tracks = reindex(list(tracks))

    for position, op in enumerate(ops, 1):
        if not isinstance(op, dict):
            raise PlanError(f"op {position}: must be a JSON object")
        kind = str(op.get("op") or "").strip().lower()
        where = f"op {position}"

        if kind == "remove":
            matches = resolve_spec(
                op.get("match", op.get("track", op.get("uri", ""))),
                tracks,
                want_all=bool(op.get("all", False)),
                context="track",
            )
            doomed = {id(t) for t in matches}
            for track in matches:
                log.append(f"remove  #{track.index:<3} {track.label}")
            tracks = [t for t in tracks if id(t) not in doomed]

        elif kind in ("remove_artist", "drop_artist"):
            needle = _norm(str(op.get("artist") or op.get("match") or ""))
            if not needle:
                raise PlanError(f'{where}: needs "artist"')
            keep: list[Track] = []
            for track in tracks:
                if needle in _norm(track.artists):
                    log.append(f"remove  #{track.index:<3} {track.label}  (artist match)")
                else:
                    keep.append(track)
            tracks = keep

        elif kind == "add":
            query = op.get("search") or op.get("query") or op.get("track")
            if not query:
                raise PlanError(f'{where}: needs "search" (for example "[ARTIST] - [SONG]")')
            track = search(str(query))
            if any(t.uri == track.uri for t in tracks) and not op.get("duplicates"):
                log.append(f"skip    {track.label}  (already in playlist)")
            else:
                target = op.get("position")
                if target is None:
                    tracks.append(track)
                    log.append(f"add     {track.label}  (end)")
                else:
                    at = max(1, min(int(target), len(tracks) + 1))
                    tracks.insert(at - 1, track)
                    log.append(f"add     {track.label}  (position {at})")

        elif kind == "move":
            matches = resolve_spec(op.get("match", op.get("track", "")), tracks, context="track")
            track = matches[0]
            if op.get("position") is None:
                raise PlanError(f'{where}: needs "position" (1-based target slot)')
            before = track.index
            tracks.remove(track)
            at = max(1, min(int(op["position"]), len(tracks) + 1))
            tracks.insert(at - 1, track)
            log.append(f"move    {track.label}  (#{before} -> position {at})")

        elif kind in ("trim", "limit"):
            if op.get("max_items") is not None:
                limit = max(0, int(op["max_items"]))
                for track in tracks[limit:]:
                    log.append(f"remove  #{track.index:<3} {track.label}  (trim to {limit} items)")
                tracks = tracks[:limit]
            if op.get("max_minutes") is not None:
                budget = float(op["max_minutes"]) * 60000.0
                while tracks and sum(t.duration_ms for t in tracks) > budget:
                    track = tracks.pop()
                    log.append(f"remove  {track.label}  (trim to {op['max_minutes']} min)")

        elif kind == "dedupe":
            seen: set[str] = set()
            kept: list[Track] = []
            for track in tracks:
                key = track.uri or track.label
                if key in seen:
                    log.append(f"remove  #{track.index:<3} {track.label}  (duplicate)")
                else:
                    seen.add(key)
                    kept.append(track)
            tracks = kept

        else:
            raise PlanError(
                f"{where}: unknown op {kind!r}. Supported: remove, remove_artist, add, move, trim, dedupe"
            )

        reindex(tracks)

    return reindex(tracks)


def load_plan(args: argparse.Namespace) -> dict:
    path = Path(args.file)
    if not path.exists():
        raise PlanError(f"Plan file not found: {path}")
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PlanError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(plan, dict):
        raise PlanError(f"{path.name} must contain a JSON object")
    ops = plan.get("ops")
    if not isinstance(ops, list):
        raise PlanError(f'{path.name} needs an "ops" array')
    return plan


def render_diff(old: list[Track], new: list[Track]) -> None:
    matcher = difflib.SequenceMatcher(
        a=[t.uri or t.label for t in old], b=[t.uri or t.label for t in new], autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i1, i2):
                print(f"    {j1 + (k - i1) + 1:>3}. {old[k].label}")
        elif tag == "delete":
            for k in range(i1, i2):
                print(f"  - {old[k].label}")
        elif tag == "insert":
            for k in range(j1, j2):
                print(f"  + {new[k].label}")
        else:  # replace
            for k in range(i1, i2):
                print(f"  - {old[k].label}")
            for k in range(j1, j2):
                print(f"  + {new[k].label}")


def _build_plan(
    session: Session, plan: dict, playlist_arg: Optional[str]
) -> tuple[str, dict, list[Track], list[Track], list[str]]:
    reference = playlist_arg or plan.get("playlist")
    if not reference:
        raise PlanError('No playlist given. Pass it on the command line or set "playlist" in the plan.')
    playlist_id = resolve_playlist(session, str(reference))
    meta, before = fetch_playlist(session, playlist_id)
    log: list[str] = []
    after = apply_ops(before, plan["ops"], lambda q: search_track(session, q), log)
    return playlist_id, meta, before, after, log


def _report(
    meta: dict,
    before: list[Track],
    after: list[Track],
    log: list[str],
    plan: dict,
    show_order: bool = True,
) -> None:
    print(_playlist_header(meta, before))
    if plan.get("note"):
        print(f"  intent: {plan['note']}")
    print()
    print("Changes")
    if not log:
        print("  (none)")
    for line in log:
        print(f"  {line}")
    changed = {
        key: value
        for key, value in (plan.get("settings") or {}).items()
        if key in ("name", "description", "public") and meta.get(key) != value
    }
    if changed:
        print("\nPlaylist details")
        for key, value in changed.items():
            print(f"  {key}: {meta.get(key)!r} -> {value!r}")
    if show_order:
        print("\nResulting order")
        render_diff(before, after)
    print()
    print(f"Before: {len(before)} tracks · {total_minutes(before)}")
    print(f"After:  {len(after)} tracks · {total_minutes(after)}")


def cmd_plan(args: argparse.Namespace, session: Session) -> int:
    plan = load_plan(args)
    playlist_id, meta, before, after, log = _build_plan(session, plan, args.playlist)
    _report(meta, before, after, log, plan, show_order=not args.summary)
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "playlist_id": playlist_id,
                    "name": meta.get("name"),
                    "changes": log,
                    "before": [t.uri for t in before],
                    "after": [t.uri for t in after],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\nWrote {out}")
    print("\nNothing was written. Apply with:  apply <playlist> --file <plan> --yes")
    return 0


# --------------------------------------------------------------------------- #
# Creating a new playlist
# --------------------------------------------------------------------------- #


def load_create_plan(path_arg: str) -> tuple[dict, str, list]:
    path = Path(path_arg)
    if not path.exists():
        raise PlanError(f"Plan file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PlanError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise PlanError(f"{path.name} must contain a JSON object")
    name = str(data.get("name") or "").strip()
    if not name:
        raise PlanError(f'{path.name} needs a "name"')
    entries = data.get("tracks")
    if not isinstance(entries, list) or not entries:
        raise PlanError(f'{path.name} needs a non-empty "tracks" array')
    return data, name, entries


def _entry_query(entry: Any) -> tuple[Any, Optional[str]]:
    if isinstance(entry, dict):
        query = entry.get("uri") or entry.get("search") or entry.get("track") or ""
        return query, entry.get("note")
    return entry, None


def resolve_entries(
    session: "Session", entries: list
) -> tuple[list[Track], list[tuple[int, str, str]]]:
    """Turn recipe entries (searches or URIs) into real tracks, keeping order."""
    tracks: list[Track] = []
    failures: list[tuple[int, str, str]] = []
    seen: set[str] = set()
    total = len(entries)
    for i, entry in enumerate(entries, 1):
        query, _note = _entry_query(entry)
        query = str(query or "").strip()
        if not query:
            failures.append((i, "(empty)", "no search text or uri"))
            continue
        try:
            if query.startswith("spotify:track:"):
                data = session.request("GET", f"/tracks/{query.split(':')[-1]}")
                track = track_from_api(data)
            else:
                track = search_track(session, query)
        except (PlanError, SpotifyError) as exc:
            failures.append((i, query, str(exc).splitlines()[0]))
            continue
        if track.uri in seen:
            failures.append((i, query, f"duplicate of an earlier pick ({track.label})"))
            continue
        seen.add(track.uri)
        tracks.append(track)
        if total > 25 and i % 25 == 0:
            print(f"  …resolved {i} of {total}")
    return tracks, failures


def cmd_create(args: argparse.Namespace, session: Session) -> int:
    data, name, entries = load_create_plan(args.file)
    description = str(data.get("description") or "").strip()
    public = bool(data.get("public", False))
    note = str(session.config.get("description_prefix") or "").strip()
    if note and not args.no_prefix and not description.startswith(note):
        description = f"{note} {description}".strip()
    if public and not args.allow_public:
        raise PlanError(
            f"This recipe asks for a public playlist. Playlists are created private, with "
            f"the description note {note!r}.\n"
            "Pass --allow-public if you really mean it — and note Spotify ignores visibility "
            "changes made through the API anyway, so it would still need setting in the app."
        )

    print(f"Resolving {len(entries)} entries for {name!r}…")
    tracks, failures = resolve_entries(session, entries)
    if failures:
        print(f"\n{len(failures)} entries did not resolve:")
        for i, query, why in failures[:12]:
            print(f"  #{i} {query!r} — {why}")
        if len(failures) > 12:
            print(f"  …and {len(failures) - 12} more")
    if not tracks:
        raise PlanError("Nothing resolved, so no playlist was created.")

    reindex(tracks)
    print(f"\n{name}  —  {len(tracks)} tracks · {total_minutes(tracks)} · {'public' if public else 'private'}")
    if description:
        print(f"  {description}")
    print()
    print_tracks(tracks)

    me = session.request("GET", "/me").get("id")
    clash = [
        p
        for p in list_playlists(session)
        if str(p.get("name") or "") == name and (p.get("owner") or {}).get("id") == me
    ]
    if clash and not args.allow_duplicate:
        raise PlanError(
            f"You already own a playlist named {name!r} ({clash[0].get('id')}).\n"
            "Rename this recipe, or pass --allow-duplicate to make a second copy."
        )

    if not args.yes and not _confirm("Create this playlist?"):
        print("\nNothing was created. Re-run with --yes to create it.")
        return 0

    created = session.request(
        "POST",
        "/me/playlists",
        body={"name": name, "description": description, "public": public, "collaborative": False},
    )
    playlist_id = created.get("id")
    if not playlist_id:
        raise SpotifyError("Spotify accepted the request but returned no playlist id")
    if not public:
        make_private(session, playlist_id)      # Spotify ignores public:false on create
    print(f"\nCreated playlist {playlist_id}")

    uris = [t.uri for t in tracks]
    for start in range(0, len(uris), MAX_ITEMS_PER_WRITE):
        session.request(
            "POST",
            f"/playlists/{playlist_id}/items",
            body={"uris": uris[start : start + MAX_ITEMS_PER_WRITE]},
        )

    got, after = _wait_for_items(session, playlist_id, uris)
    if got != uris:
        print(
            f"  WARNING: expected {len(uris)} items in a specific order, found {len(got)}.",
            file=sys.stderr,
        )
        print(f"    inspect with:  show {playlist_id}", file=sys.stderr)
        return 1

    url = (created.get("external_urls") or {}).get("spotify") or (
        f"https://open.spotify.com/playlist/{playlist_id}"
    )
    print(f"  verified: {len(got)} tracks · {total_minutes(after)}")

    final = session.request("GET", f"/playlists/{playlist_id}")
    is_public = bool(final.get("public"))
    print(f"  visibility: {'public' if is_public else 'private'}")
    if is_public and not public:
        print(
            "  note: this playlist ended up public. Spotify ignores visibility on the API, "
            "so it can only be made private in the Spotify app.",
            file=sys.stderr,
        )
    print(f"  {url}")
    return 0


# --------------------------------------------------------------------------- #
# All-time collection snapshot + all-time top ranking
# --------------------------------------------------------------------------- #


def _record_from_track_obj(obj: dict) -> dict:
    album = obj.get("album") or {}
    return {
        "uri": obj.get("uri") or "",
        "id": obj.get("id"),
        "title": obj.get("name") or "",
        "artists": [a.get("name", "") for a in (obj.get("artists") or []) if a.get("name")],
        "album": album.get("name") or "",
        "release_year": (album.get("release_date") or "")[:4] or None,
        "duration_ms": int(obj.get("duration_ms") or 0),
        "is_local": bool(obj.get("is_local")),
    }


#: The index only needs these track keys. Spotify's full track objects carry
#: album images, markets, external ids and URLs: ~13x the bytes per page
#: (measured: 198 KB -> 15 KB per 50 liked tracks, 360 KB -> 27 KB per 100 playlist items).
_INDEX_TRACK_FIELDS = "uri,id,name,artists(name),album(name,release_date),duration_ms,is_local"
_INDEX_LIKED_FIELDS = "total,items(added_at,track({0}),item({0}))".format(_INDEX_TRACK_FIELDS)
_INDEX_TOP_FIELDS = f"total,items({_INDEX_TRACK_FIELDS})"
_INDEX_ARTIST_FIELDS = "total,items(id,name)"
_INDEX_ITEM_FIELDS = "total,items(item({0}),track({0}))".format(_INDEX_TRACK_FIELDS)
PAGE_WORKERS = 4        # parallel page fetches (matches the Session connection pool)
MIN_REQUEST_INTERVAL = 0.2   # s between request starts: 5/s pacing, see Session.request


def _paged(
    session: Session,
    path: str,
    params: Optional[dict] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> list[dict]:
    """Fetch every page of an offset-paged endpoint.

    Page one carries the real `total`; every other page is independent (offset
    is explicit), so they are fetched in parallel over the Session's kept-alive
    connections. A ~300-page library index takes ~20 s instead of ~3.5 min.
    `progress(items_so_far, total)` is called as pages arrive when given.
    """
    params = dict(params or {})
    params.setdefault("limit", 50)
    try:
        first = session.request("GET", path, params=dict(params, offset=0))
    except SpotifyError as exc:
        print(f"  stopped paging at offset 0: {exc}", file=sys.stderr)
        return []
    batch = first.get("items") or []
    total = int(first.get("total") or 0)
    out: list[dict] = list(batch)
    if progress:
        progress(len(out), max(total, len(out)))
    size = len(batch) or int(params["limit"])
    offsets = list(range(len(batch), total, size)) if total > len(batch) else []
    if not offsets:
        return out

    def fetch(offset: int) -> list[dict]:
        try:
            page = session.request("GET", path, params=dict(params, offset=offset))
        except SpotifyError as exc:
            print(f"  stopped paging at offset {offset}: {exc}", file=sys.stderr)
            return []
        return page.get("items") or []

    if len(offsets) == 1 or PAGE_WORKERS <= 1:
        pages = [(offset, fetch(offset)) for offset in offsets]
    else:
        with ThreadPoolExecutor(max_workers=min(PAGE_WORKERS, len(offsets)),
                                thread_name_prefix="curator-page") as pool:
            pages = list(zip(offsets, pool.map(fetch, offsets)))
    for _offset, items in pages:
        out.extend(items)
        if progress:
            progress(len(out), max(total, len(out)))
    return out


def cmd_collect(args: argparse.Namespace, session: Session,
                progress: Optional[Callable[[str], None]] = None) -> int:
    """Cache the library. `progress(text)` gets short live status lines (wizard)."""

    def say(text: str) -> None:
        print(text)
        if progress:
            try:
                progress(text)
            except Exception:  # noqa: BLE001 - a status line must never stop the index
                pass

    def counter(label: str) -> Callable[[int, int], None]:
        last = [0.0]

        def tick(got: int, total: int) -> None:
            now = time.monotonic()
            if got >= total or now - last[0] >= 0.5:
                last[0] = now
                say(f"{label}: {got:,} / {total:,}")

        return tick

    me = session.request("GET", "/me")
    user_id = me.get("id")
    snapshot: dict = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "user": user_id,
        "tracks": {},
        "liked": {},
        "top_tracks": [],
        "top_artists": [],
        "playlists": [],
    }

    def remember(rec: dict) -> None:
        if rec.get("uri"):
            snapshot["tracks"].setdefault(rec["uri"], rec)

    say("Reading liked songs…")
    for entry in _paged(session, "/me/tracks", {"fields": _INDEX_LIKED_FIELDS},
                        counter("Liked songs")):
        obj = entry.get("track") or entry.get("item") or {}
        rec = _record_from_track_obj(obj)
        if not rec["uri"]:
            continue
        remember(rec)
        snapshot["liked"][rec["uri"]] = entry.get("added_at")
    say(f"  {len(snapshot['liked'])} saved tracks")

    say("Reading all-time affinity ranking (long_term)…")
    for obj in _paged(session, "/me/top/tracks",
                      {"time_range": "long_term", "fields": _INDEX_TOP_FIELDS},
                      counter("Top tracks")):
        rec = _record_from_track_obj(obj)
        if rec["uri"]:
            remember(rec)
            snapshot["top_tracks"].append(rec["uri"])
    say(f"  {len(snapshot['top_tracks'])} ranked tracks")

    for i, artist in enumerate(
        _paged(session, "/me/top/artists",
               {"time_range": "long_term", "fields": _INDEX_ARTIST_FIELDS}), 1
    ):
        snapshot["top_artists"].append(
            {"rank": i, "id": artist.get("id"), "name": artist.get("name")}
        )
    say(f"  {len(snapshot['top_artists'])} ranked artists")

    say("Reading playlists…")
    playlists = list_playlists(session)
    unique: list[dict] = []
    seen_playlist_ids: set[str] = set()
    for pl in playlists:
        if not pl.get("id"):
            continue
        if pl["id"] in seen_playlist_ids:
            # The paged /me/playlists listing can repeat an entry; never double-count it.
            print(f"  (skipping duplicate listing of {pl.get('name')!r})")
            continue
        seen_playlist_ids.add(pl["id"])
        unique.append(pl)

    for number, pl in enumerate(unique, 1):
        pid = pl["id"]
        uris: list[str] = []
        for entry in _paged(session, f"/playlists/{pid}/items",
                            {"limit": 100, "fields": _INDEX_ITEM_FIELDS}):
            obj = entry.get("item") or entry.get("track") or {}
            rec = _record_from_track_obj(obj)
            if rec["uri"]:
                remember(rec)
                uris.append(rec["uri"])
        snapshot["playlists"].append(
            {
                "id": pid,
                "name": pl.get("name"),
                "owned": (pl.get("owner") or {}).get("id") == user_id,
                "count": len(uris),
                "uris": uris,
            }
        )
        say(f"Playlists {number}/{len(unique)} - {pl.get('name')!r}: {len(uris)} items")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    print(
        f"\nCached {len(snapshot['tracks'])} distinct tracks "
        f"across {len(snapshot['playlists'])} playlists -> {out} "
        f"({out.stat().st_size / 1e6:.1f} MB)"
    )
    return 0


def _short(text: str, width: int) -> str:
    text = str(text)
    return text if len(text) <= width else text[: width - 1] + "…"


def _dedupe_key(rec: dict) -> tuple[str, str]:
    primary = (rec.get("artists") or [""])[0]
    return (_norm(rec.get("title")), _norm(primary))


def cmd_alltime(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Rank an all-time top-N from a collection snapshot (saved + playlists + affinity)."""
    source = Path(args.source)
    if not source.exists():
        raise PlanError(f"No snapshot at {source}. Run:  py -3 curator.py collect")
    data = json.loads(source.read_text(encoding="utf-8"))
    tracks: dict = data.get("tracks") or {}
    liked: dict = data.get("liked") or {}
    top: list = data.get("top_tracks") or []
    playlists: list = data.get("playlists") or []

    rank_of = {uri: i for i, uri in enumerate(top, 1)}
    owned_hits: dict[str, int] = {}
    any_hits: dict[str, int] = {}
    seen_ids: set[str] = set()
    unique_playlists: list[dict] = []
    for pl in playlists:
        pid = pl.get("id")
        if pid and pid in seen_ids:
            continue
        if pid:
            seen_ids.add(pid)
        unique_playlists.append(pl)
    for pl in unique_playlists:
        for uri in set(pl.get("uris") or []):
            any_hits[uri] = any_hits.get(uri, 0) + 1
            if pl.get("owned"):
                owned_hits[uri] = owned_hits.get(uri, 0) + 1

    total_ranked = max(1, len(top))
    rows: list[dict] = []
    for uri, rec in tracks.items():
        if rec.get("is_local") or not uri.startswith("spotify:track:"):
            continue
        rank = rank_of.get(uri)
        rank_score = 0.0 if rank is None else 1.0 - (rank - 1) / total_ranked
        saved = uri in liked
        hits = owned_hits.get(uri, 0)
        score = args.w_saved * (1 if saved else 0) + args.w_playlist * hits + args.w_rank * rank_score
        rows.append(
            {
                "uri": uri,
                "title": rec.get("title") or "",
                "artists": ", ".join(rec.get("artists") or []),
                "album": rec.get("album") or "",
                "release_year": rec.get("release_year"),
                "duration_ms": rec.get("duration_ms") or 0,
                "saved": saved,
                "saved_at": liked.get(uri),
                "owned_playlists": hits,
                "all_playlists": any_hits.get(uri, 0),
                "replay_rank": rank,
                "rank_score": round(rank_score, 4),
                "score": round(score, 2),
            }
        )

    rows.sort(key=lambda r: (-r["score"], r["replay_rank"] or 10**9, r["title"].lower()))

    picked: list[dict] = []
    seen: dict[tuple, dict] = {}
    merged = 0
    for row in rows:
        key = _dedupe_key(row)
        if key in seen:
            merged += 1
            seen[key]["alt_uris"].append(row["uri"])
            continue
        if len(picked) >= args.top:
            continue
        row = dict(row, alt_uris=[])
        seen[key] = row
        picked.append(row)

    print(
        f"Considered {len(rows)} tracks · {len(liked)} liked · {len(top)} ranked · "
        f"{sum(1 for p in unique_playlists if p.get('owned'))} owned playlists"
    )
    if merged:
        print(f"Merged {merged} duplicate versions (same song, different release)")
    print(
        f"Weights — saved: {args.w_saved:g}x · owned playlist: {args.w_playlist:g}x · "
        f"replay rank: 0-{args.w_rank:g}\n"
    )

    header = f"{'#':>3}  {'track':<42}{'artist':<26}{'saved':>6}{'lists':>6}{'replay':>8}{'score':>8}"
    print(header)
    print("-" * len(header))
    for i, row in enumerate(picked, 1):
        replay = str(row["replay_rank"]) if row["replay_rank"] else "—"
        print(
            f"{i:>3}  {_short(row['title'], 42):<42}{_short(row['artists'], 26):<26}"
            f"{'yes' if row['saved'] else '—':>6}{row['owned_playlists']:>6}{replay:>8}{row['score']:>8.0f}"
        )

    # --- summary stats ----------------------------------------------------
    saved_n = sum(1 for r in picked if r["saved"])
    ranked_n = sum(1 for r in picked if r["replay_rank"])
    unranked_n = len(picked) - ranked_n
    minutes = sum(r["duration_ms"] for r in picked) / 60000
    artists: dict[str, int] = {}
    decades: dict[str, int] = {}
    years: dict[str, int] = {}
    for row in picked:
        for name in (row["artists"].split(", ") if row["artists"] else ["unknown"]):
            artists[name] = artists.get(name, 0) + 1
        year = row.get("release_year")
        if year and str(year).isdigit():
            decades[f"{int(year) // 10 * 10}s"] = decades.get(f"{int(year) // 10 * 10}s", 0) + 1
        if row.get("saved_at"):
            years[str(row["saved_at"])[:4]] = years.get(str(row["saved_at"])[:4], 0) + 1

    print(f"\n{len(picked)} tracks · {minutes:.0f} min ({minutes / 60:.1f} h)")
    print(f"  saved (liked): {saved_n}   with a replay rank: {ranked_n}   likes-only: {unranked_n}")
    top_artists = sorted(artists.items(), key=lambda kv: -kv[1])[:8]
    print("  artists: " + ", ".join(f"{n} ({c})" for n, c in top_artists))
    if decades:
        print("  released: " + ", ".join(f"{d} {c}" for d, c in sorted(decades.items())))
    if years:
        print("  saved in: " + ", ".join(f"{y} {c}" for y, c in sorted(years.items())))

    detail = Path(args.details)
    detail.parent.mkdir(parents=True, exist_ok=True)
    detail.write_text(
        json.dumps(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "weights": {"saved": args.w_saved, "owned_playlist": args.w_playlist, "replay_rank": args.w_rank},
                "source": str(source),
                "tracks": picked,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    recipe = Path(args.recipe)
    recipe.parent.mkdir(parents=True, exist_ok=True)
    recipe.write_text(
        json.dumps(
            {
                "name": args.name,
                "description": (
                    "All-time top "
                    f"{len(picked)} — ranked by saved/liked status and repeat appearance in your "
                    "own playlists, broken down by Spotify's long-term affinity ranking."
                ),
                "public": False,
                "tracks": [r["uri"] for r in picked],
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"\nDetails: {detail}\nRecipe:  {recipe}")
    print(f"Create it:  py -3 curator.py create --file {recipe} --yes")
    return 0


# --------------------------------------------------------------------------- #
# stats.fm: live playback + a local play log
# --------------------------------------------------------------------------- #

STATSFM_API = "https://api.stats.fm/api/v1"
PLAYS_PATH = HERE / "snapshots" / "plays.jsonl"


def _statsfm_get(path: str) -> dict:
    """stats.fm reads need no token for public profiles."""
    url = path if path.startswith("http") else STATSFM_API + path
    req = urllib.request.Request(
        url, headers={"User-Agent": "bionic-curator/1.0", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:160]
        raise SpotifyError(f"stats.fm returned {exc.code} for {path}: {detail}", exc.code) from exc
    except urllib.error.URLError as exc:
        raise SpotifyError(f"Could not reach stats.fm: {exc.reason}") from exc


def _statsfm_user(config: dict) -> str:
    user = str(config.get("statsfm_user") or "").strip()
    if not user:
        raise PlanError('No stats.fm user set. Add "statsfm_user" to config.json.')
    return urllib.parse.quote(user)


def _mmss(ms: int) -> str:
    seconds = max(0, ms) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def cmd_now(args: argparse.Namespace, session: Session) -> int:
    item = _statsfm_get(f"/users/{_statsfm_user(session.config)}/streams/current").get("item") or {}
    track = item.get("track") or {}
    if not track:
        print("Nothing is playing right now.")
        return 0
    total = int(track.get("durationMs") or 0)
    progress = int(item.get("progressMs") or 0)
    pct = (progress / total * 100) if total else 0
    artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []))
    live = bool(item.get("isPlaying"))
    print()
    print(f"  {accent('●')}  {value(track.get('name'))}  {muted('·')}  {muted(artists)}")
    print(
        f"     {value(_mmss(progress) + ' / ' + _mmss(total))}"
        f"  {(ok('playing') if live else warn('paused'))}"
        f"  {muted('·')}  {value(str(int(pct)) + '%')}"
        f"  {muted('·')}  {muted(str(item.get('deviceName')))}"
    )
    print()
    return 0


def _load_seen(path: Path) -> set:
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    seen.add(str(json.loads(line).get("key")))
                except json.JSONDecodeError:
                    pass
    return seen


def _sync_once(session: Session, path: Path) -> tuple[int, int]:
    data = _statsfm_get(f"/users/{_statsfm_user(session.config)}/streams/recent?limit=50")
    items = data.get("items") or []
    seen = _load_seen(path)
    added = 0
    with path.open("a", encoding="utf-8") as handle:
        for item in items:
            track = item.get("track") or {}
            key = f"{item.get('endTime')}|{track.get('id')}"
            if key in seen:
                continue
            seen.add(key)
            record = {
                "key": key,
                "end_time": item.get("endTime"),
                "played_ms": item.get("durationMs"),
                "track_id": track.get("id"),
                "title": track.get("name"),
                "artists": [a.get("name") for a in (track.get("artists") or [])],
                "track_ms": track.get("durationMs"),
                "context": item.get("contextId"),
                "platform": item.get("platform"),
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            added += 1
    return added, len(seen)


def cmd_sync(args: argparse.Namespace, session: Session) -> int:
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        added, total = _sync_once(session, path)
        print(f"[{time.strftime('%H:%M:%S')}] +{added} new plays ({total} stored) -> {path}")
        if not args.every:
            break
        time.sleep(max(30, args.every))
    return 0


def cmd_playstats(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    path = Path(args.source)
    if not path.exists():
        raise PlanError(f"No play log at {path}. Run:  py -3 curator.py sync")
    plays = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                plays.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if not plays:
        print("Play log is empty.")
        return 0

    def when(play: dict) -> Optional[datetime.datetime]:
        raw = str(play.get("end_time") or "").replace("Z", "+00:00")
        try:
            return datetime.datetime.fromisoformat(raw)
        except ValueError:
            return None

    now = datetime.datetime.now(datetime.timezone.utc)
    times = [t for t in (when(p) for p in plays) if t]
    played = sum(int(p.get("played_ms") or 0) for p in plays)
    today = sum(1 for t in times if (now - t).total_seconds() < 86400)
    week = sum(1 for t in times if (now - t).total_seconds() < 604800)
    say_title("play log", f"{len(plays)} plays")
    print(
        f"  {value(str(round(played / 60000)) + ' min')} {muted('listened')}"
        f"   {muted('·')}   {value(str(today))} {muted('today')}"
        f"   {muted('·')}   {value(str(week))} {muted('7d')}"
    )
    if times:
        print(f"  {muted(str(min(times).date()) + ' → ' + str(max(times).date()) + ' UTC')}")
    print()

    counts: dict[str, list] = {}
    short = 0
    for play in plays:
        label = f"{play.get('title') or '?'} — {', '.join(play.get('artists') or [])}"
        bucket = counts.setdefault(label, [0, 0])
        bucket[0] += 1
        bucket[1] += int(play.get("played_ms") or 0)
        track_ms = int(play.get("track_ms") or 0)
        if track_ms and int(play.get("played_ms") or 0) / track_ms < 0.9:
            short += 1

    print(f"  {muted('top tracks')}")
    print(f"  {rule()}")
    for label, bucket in sorted(counts.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))[:10]:
        print(
            f"  {value(f'{bucket[0]}x'.ljust(4))} {_short(label, 34).ljust(34)} "
            f"{muted(f'{bucket[1] / 60000:.1f}m')}"
        )
    if short:
        print()
        print(f"  {warn('!')} {muted(f'{short} of {len(plays)} plays stopped before 90% — likely skips')}")
    print()
    print(
        muted(
            "  This log only covers plays captured since sync started. "
            "Lifetime totals need the Spotify export."
        )
    )
    print()
    return 0


# --------------------------------------------------------------------------- #
# Playback control + voice
# --------------------------------------------------------------------------- #

LISTENER_PY = HERE / "listen_py.py"         # the only listener, ~140 ms startup
MIC_CHECK_PS1 = HERE / "mic-check.ps1"          # backend for the `mic` command
PLAYLIST_CACHE = HERE / "snapshots" / "playlists.json"
VOICE_PHRASES_FILE = HERE / "snapshots" / "voice-phrases.txt"

VOICE_HELP = [
    ("playback", ["play", "pause", "stop", "next", "skip", "back", "replay",
                  "play last"]),
    ("mic", [" / ".join(DEFAULT_WAKE_PHRASES)]
            + [f"{phrase} <request>" for phrase in DEFAULT_WAKE_PHRASES]
            + ["stop listening"]),
    ("music", ["play <playlist>", "play liked songs", "play song <title>",
               "play album <name>", "play artist <name>"]),
    ("mix", ["mix <n> <song>", "mix <song> playlist"]),
    ("history", ["what did i play", "history"]),
    ("undo", ["undo"]),
    ("queue", ["queue <song>", "queue playlist <name>", "queue artist <name>",
               "skip queued", "clear queue"]),
    ("volume", ["volume <0-100>", "louder", "quieter", "mute", "unmute"]),
    ("seek", ["skip ahead 30", "go back 15", "restart"]),
    ("repeat", ["repeat on", "repeat off", "repeat song"]),
    ("likes", ["like this", "unlike this"]),
    ("shuffle", ["shuffle on", "shuffle off"]),
    ("info", ["what is playing"]),
    ("app", ["commands", "close"]),
]


def voice_help() -> list:
    """VOICE_HELP with the mic row built from the activation phrases in force now.

    Settings -> Activation Phrases edits those, so the Commands card and
    `voice --help` must list the user's own phrases, not the built-in pair.
    """
    phrases = wake_phrases()
    rows = []
    for group, examples in VOICE_HELP:
        if group == "mic":
            examples = ([" / ".join(phrases)]
                        + [f"{phrase} <request>" for phrase in phrases]
                        + ["stop listening"])
        rows.append((group, examples))
    return rows

VOICE_MAP = {
    "play": "play",
    "resume": "play",
    "pause": "pause",
    # "stop" pauses the song, exactly like "pause" (and its longer forms below).
    # The microphone has its own phrase: "stop listening" (see below) - phrases
    # match longest first, so the "stop" inside "stop listening" never fires
    # pause; "stop" alone never turns voice activation off.
    "stop the music": "pause",
    "stop music": "pause",
    "stop playback": "pause",
    "stop": "pause",
    "next": "next",
    # "skip" (and anything built round it: skip it / skip this song / skip to
    # next) is Spotify's own next track. "skip ahead N" is caught earlier as a
    # seek and "skip queued" is the longer phrase below, so they win.
    "skip": "next",
    "next song": "next",
    "next track": "next",
    "skip it": "next",
    "skip this": "next",
    "skip this song": "next",
    "skip to next": "next",
    "previous": "prev",
    "back": "prev",
    "like this": "like",
    "save this": "like",
    "unlike this": "unlike",
    "louder": "volup",
    "volume up": "volup",
    "quieter": "voldown",
    "volume down": "voldown",
    "what is playing": "player",
    "shuffle on": "shuffleon",
    "shuffle off": "shuffleoff",
    "stop listening": "quit",
    "skip queued": "skipqueued",
    "skip the queued song": "skipqueued",
    "remove last queued": "skipqueued",
    "remove queued": "skipqueued",
    "close": "close",
    "close program": "close",
    "exit": "close",
    "quit program": "close",
    "shut down": "close",
}


def _current(session: Session) -> tuple[dict, dict]:
    state = session.request("GET", "/me/player") or {}
    return state, (state.get("item") or {})


# --------------------------------------------------------------------------- #
# Client bridge: working with any Spotify client (e.g. Spotifast)
# --------------------------------------------------------------------------- #
# Curator drives playback through the Spotify Web API only. Third-party clients
# built on librespot - Spotifast, for one - accept pause and queue writes but
# answer 403 "Restriction violated" to play / next / previous / seek / volume.
# When a player write is refused like that and Spotifast is the client playing
# here, the same action is handed to Spotifast's own local CLI
# (`spotifast.exe next`), which talks to the running instance directly. The
# caller's read-back still decides the ✓ or ✗. Nothing in here runs for the
# official Spotify client, or when the Web API write simply works.
SPOTIFAST_EXE = (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Spotifast"
                 / "spotifast.exe")
#: Spotify desktop clients `launch` / `window` know about.
CLIENT_EXES = ("spotify.exe", "spotifast.exe")


def _client_to_start() -> tuple:
    """(exe name, path or None) of the client `launch` should start.

    A client that is already running is never started twice. Otherwise Spotifast
    is used when its exe is installed, and the official client is opened through
    its own `spotify:` link handler.
    """
    if SPOTIFAST_EXE.exists():
        return "spotifast.exe", str(SPOTIFAST_EXE)
    return "spotify.exe", None


def _spotifast_verb(method: str, path: str, params: Optional[dict],
                    body: Optional[dict]) -> Optional[tuple]:
    """The Spotifast CLI call equal to a Web API player write, or None."""
    params = params or {}
    body = body or {}
    if method == "PUT" and path == "/me/player/play":
        uri = str(body.get("context_uri") or "")
        offset = body.get("offset") or {}
        if offset.get("uri"):
            uri = str(offset["uri"])          # a track inside its album context
        if not uri:
            uris = body.get("uris") or []
            uri = str(uris[0]) if len(uris) == 1 else ""
        return ("play-uri", uri) if uri else ("play",)
    if method == "PUT" and path == "/me/player/pause":
        return ("pause",)
    if method == "POST" and path == "/me/player/next":
        return ("next",)
    if method == "POST" and path == "/me/player/previous":
        return ("previous",)
    if method == "PUT" and path == "/me/player/seek" and "position_ms" in params:
        return ("seek-to", max(0, int(params["position_ms"]) // 1000))
    if method == "PUT" and path == "/me/player/volume" and "volume_percent" in params:
        return ("volume", int(params["volume_percent"]))
    if method == "PUT" and path == "/me/player/shuffle" and "state" in params:
        return ("shuffle", "on" if str(params["state"]).lower() == "true" else "off")
    if method == "PUT" and path == "/me/player/repeat" and "state" in params:
        return ("repeat", str(params["state"]))
    return None


def _spotifast_active(session: Session) -> bool:
    """True when Spotifast is running here and plays on the active device."""
    if not SPOTIFAST_EXE.exists() or "spotifast.exe" not in _running({"spotifast.exe"}):
        return False
    try:
        state = _player_state(session)
    except SpotifyError:
        return False
    return "spotifast" in str((state.get("device") or {}).get("name") or "").casefold()


def _spotifast_run(verb: tuple) -> bool:
    """Run one Spotifast CLI verb; True when the CLI accepted it."""
    try:
        done = subprocess.run(
            [str(SPOTIFAST_EXE), *[str(part) for part in verb]],
            capture_output=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _player_write(session: Session, method: str, path: str,
                  params: Optional[dict] = None, body: Optional[dict] = None) -> dict:
    """A Web API player write, with the Spotifast CLI as the fallback on a 403.

    Anything the API accepts - or refuses for another reason (404 no device, 429
    quota, network) - behaves exactly as `session.request` always has.
    """
    try:
        return session.request(method, path, params=params, body=body)
    except SpotifyError as exc:
        if exc.status != 403:
            raise
        verb = _spotifast_verb(method, path, params, body)
        if verb and _spotifast_active(session) and _spotifast_run(verb):
            return {}
        raise


def _start_playback(session: Session, body: dict) -> None:
    """Start playback, waking a device if none is active.

    Spotify answers 404 NO_ACTIVE_DEVICE whenever nothing is playing and no
    device is currently selected; naming one explicitly starts it.
    """
    try:
        _player_write(session, "PUT", "/me/player/play", body=body)
        return
    except SpotifyError as exc:
        if exc.status != 404:
            raise
    device = _first_device(session)
    if not device:
        raise PlanError("no Spotify device is available - open Spotify on a device first")
    _player_write(session, "PUT", "/me/player/play", params={"device_id": device}, body=body)


def _first_device(session: Session) -> Optional[str]:
    devices = (session.request("GET", "/me/player/devices") or {}).get("devices") or []
    usable = [d for d in devices if d.get("id") and not d.get("is_restricted")]
    if not usable:
        return None
    usable.sort(key=lambda d: 0 if d.get("type") == "Computer" else 1)
    return str(usable[0]["id"])


def _require_track(session: Session) -> str:
    _, item = _current(session)
    uri = item.get("uri")
    if not uri:
        raise PlanError("Nothing is playing — Spotify needs an active device with a track on it.")
    return uri


# --------------------------------------------------------------------------- #
# Liked Songs: like / unlike the playing track
# --------------------------------------------------------------------------- #
#: Result lines for a like / unlike that had nothing left to change. `undo`
#: reads these to know no write happened (so there is nothing to reverse).
LIKED_ALREADY = "already liked"
LIKED_ABSENT = "wasn't in liked songs"


def _saved_flags(session: Session, uris: list) -> list:
    """Per URI: is it in Liked Songs? One GET /me/library/contains for all."""
    if not uris:
        return []
    found = session.request("GET", "/me/library/contains", params={"uris": ",".join(uris)})
    return [bool(value) for value in (found or [])][: len(uris)]


def _liked_copies(item: dict, exclude: str = "") -> list:
    """URIs of Liked Songs entries for the same recording as `item`.

    Spotify's catalog often carries one song twice (a re-release, or a "feat."
    credit written differently) and the copy that is playing is not always the
    copy that was saved - the saved twin then stays in Liked Songs while the
    played copy reports "not liked". A twin only counts when the normalized
    title and the primary artist are identical and the lengths are within 2 s.
    Uses the cached library snapshot: no API calls.
    """
    uri = item.get("uri") or ""
    title = _norm(item.get("name") or "")
    artists = item.get("artists") or []
    artist = _norm((artists[0] or {}).get("name") or "") if artists else ""
    duration = int(item.get("duration_ms") or 0)
    if not title or not artist:
        return []
    tracks = _collection_tracks()
    liked = _COLLECTION["liked"]
    copies = []
    for other, rec in tracks.items():
        if other in (uri, exclude) or other not in liked:
            continue
        names = rec.get("artists") or []
        if not names or _norm(names[0]) != artist or _norm(rec.get("title") or "") != title:
            continue
        other_ms = int(rec.get("duration_ms") or 0)
        if duration and other_ms and abs(other_ms - duration) > 2000:
            continue
        copies.append(other)
    return copies


def _write_liked(session: Session, uris: list, want: bool) -> bool:
    """Save (`want=True`) or remove `uris` from Liked Songs; read the change back."""
    session.request("PUT" if want else "DELETE", "/me/library",
                    params={"uris": ",".join(uris)})
    return _settles(lambda: all(saved == want for saved in _saved_flags(session, uris)))


def _set_liked(session: Session, item: dict, want: bool) -> str:
    """like / unlike the playing track, and say only what actually happened.

    The old version wrote blind and read the result back: a song that was not
    saved to begin with came back "removed from liked ✓" without a single thing
    changed, and a saved *twin* of the playing copy stayed in Liked Songs. Now:
      * the current state is read first - already liked / wasn't in liked songs
        are reported as such (marked ✓, because Spotify confirmed the state);
      * `unlike` also removes saved copies of the same recording (see
        `_liked_copies`), and `like` treats a saved twin as already liked;
      * only a real write gets "liked it" / "removed from liked", marked ✓ or ✗
        by the read-back.
    """
    uri = item.get("uri") or ""
    if not uri:
        raise PlanError("Nothing is playing — Spotify needs an active device with a track on it.")
    targets = [uri] + _liked_copies(item)
    try:
        flags = _saved_flags(session, targets)
    except SpotifyError:
        flags = [not want] * len(targets)      # unreadable: let the write decide
    if want:
        if any(flags):
            return _mark(LIKED_ALREADY, True)  # this copy, or its saved twin
        pending = [uri]
    else:
        pending = [target for target, saved in zip(targets, flags) if saved]
        if not pending:
            return _mark(LIKED_ABSENT, True)
    ok = _write_liked(session, pending, want)
    if want:
        return _mark("liked it", ok)
    label = "removed from liked" if len(pending) == 1 \
        else f"removed from liked ({len(pending)} copies of the song)"
    return _mark(label, ok)


# --------------------------------------------------------------------------- #
# Write confirmation
# --------------------------------------------------------------------------- #
#: Added to the end of a result line once Spotify's own read-back shows the
#: write landed ("liked it ✓") ... and when it shows it did not ("liked it ✗").
CONFIRMED_MARK = "✓"
UNCONFIRMED_MARK = "✗"
#: How often and how long a read-back polls before giving up. Spotify answers a
#: write before its read side catches up; the first check usually passes.
VERIFY_DELAY = 0.15
VERIFY_TRIES = 4


def _mark(result: str, confirmed: Optional[bool]) -> str:
    """`result` plus its confirmation mark: ✓ when the read-back agrees, ✗ when
    it does not. None (nothing could be checked) leaves the line unmarked."""
    if confirmed is None:
        return result
    return f"{result} {CONFIRMED_MARK if confirmed else UNCONFIRMED_MARK}"


def _settles(check: Callable[[], bool], tries: Optional[int] = None,
             delay: Optional[float] = None) -> bool:
    """True as soon as `check()` passes - polled briefly, because a write's read
    side lags behind it.

    A read that fails (offline, quota lock) counts as "not confirmed": the
    action's own result stands, it simply goes unmarked.
    """
    count = VERIFY_TRIES if tries is None else max(1, tries)
    pause = VERIFY_DELAY if delay is None else delay
    for attempt in range(count):
        try:
            if check():
                return True
        except SpotifyError:
            pass
        if attempt + 1 < count and pause > 0:
            time.sleep(pause)
    return False


def _player_state(session: Session) -> dict:
    """GET /me/player as a dict ({} when nothing is active)."""
    return session.request("GET", "/me/player") or {}


def _is_playing(session: Session) -> bool:
    return bool(_player_state(session).get("is_playing"))


def _device_volume(session: Session) -> Optional[int]:
    value = (_player_state(session).get("device") or {}).get("volume_percent")
    return int(value) if value is not None else None


def _queued_uris(session: Session) -> list:
    """URIs waiting in Spotify's queue, in order."""
    state = session.request("GET", "/me/player/queue") or {}
    return [t.get("uri") for t in (state.get("queue") or []) if t.get("uri")]


def _started(session: Session, result: str) -> str:
    """`result` for a start request, marked once Spotify reports it playing."""
    return _mark(result, _settles(lambda: _is_playing(session)))


# --------------------------------------------------------------------------- #
# Playing one track inside a context
# --------------------------------------------------------------------------- #
# The desktop client ignores `PUT /me/player/play {"uris": [one track]}`: it
# answers 204, plays nothing and stops what was on (Spotify community,
# "me/player/play returns 204 but does not start playback and clears current
# playback: desktop"). Only `context_uri` requests start playback there. So a
# single track is started inside its ALBUM context at that track's offset:
# Spotify plays it, carries on the way it does for any album, and its own
# autoplay (app Settings > Autoplay) continues when the context ends. The bare
# `uris` form is only the last resort when the album cannot be resolved.

ALBUM_CACHE_FILE = HERE / "snapshots" / "album-context.json"
_ALBUM_CACHE: dict = {}          # track uri -> {"album": uri, "number": 1-based}
_ALBUM_CACHE_LOADED = False


def _album_cache() -> dict:
    """Load the track -> album map once (one GET /tracks/{id} per song, ever)."""
    global _ALBUM_CACHE_LOADED
    if not _ALBUM_CACHE_LOADED:
        _ALBUM_CACHE_LOADED = True
        try:
            data = json.loads(ALBUM_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _ALBUM_CACHE.update({str(k): v for k, v in data.items()
                                     if isinstance(v, dict) and v.get("album")})
        except (OSError, json.JSONDecodeError):
            pass
    return _ALBUM_CACHE


def _save_album_cache() -> None:
    try:
        ALBUM_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ALBUM_CACHE_FILE.write_text(json.dumps(_ALBUM_CACHE, ensure_ascii=False, indent=0),
                                    encoding="utf-8")
    except OSError:
        pass


def album_context_for(session: Session, track_uri: str, album_hint: str = "",
                      number_hint: int = 0) -> tuple:
    """(album URI, 1-based track number) for a track; ("", 0) when unknown.

    A hint from search results costs nothing; otherwise one `GET /tracks/{id}`
    answers it and the pair is cached in snapshots/album-context.json. Any
    refusal (quota lock, missing scope, network) just means "unknown" - the
    caller falls back to the plain request.
    """
    if not isinstance(track_uri, str) or not track_uri.startswith("spotify:track:"):
        return "", 0
    cache = _album_cache()
    if album_hint:
        number = int(number_hint or (cache.get(track_uri) or {}).get("number") or 0)
        if (cache.get(track_uri) or {}).get("album") != album_hint:
            cache[track_uri] = {"album": album_hint, "number": number}
            _save_album_cache()
        return album_hint, number
    hit = cache.get(track_uri) or {}
    if hit.get("album"):
        return str(hit["album"]), int(hit.get("number") or 0)
    track_id = track_uri.rsplit(":", 1)[-1]
    try:
        data = session.request("GET", f"/tracks/{track_id}") or {}
    except SpotifyError:
        return "", 0
    album = (data.get("album") or {}).get("uri") or ""
    number = int(data.get("track_number") or 0)
    if album:
        cache[track_uri] = {"album": album, "number": number}
        _save_album_cache()
    return album, number


def track_play_body(session: Session, track_uri: str, album_hint: str = "",
                    number_hint: int = 0, position_ms: int = 0) -> dict:
    """Body for PUT /me/player/play that starts one track the way Spotify plays it."""
    album, _number = album_context_for(session, track_uri, album_hint, number_hint)
    if album:
        body: dict = {"context_uri": album, "offset": {"uri": track_uri}}
    else:
        body = {"uris": [track_uri]}
    if position_ms and position_ms > 0:
        body["position_ms"] = int(position_ms)
    return body


def _play_one_track(session: Session, track_uri: str, album_hint: str = "",
                    number_hint: int = 0, position_ms: int = 0) -> None:
    """Start one track inside its album context so Spotify keeps going after it.

    Tries the album at the track's URI, then at its track number (a relinked /
    substituted id is not in the album listing), then the bare `uris` form.
    """
    album, number = album_context_for(session, track_uri, album_hint, number_hint)
    bodies: list = []
    if album:
        bodies.append({"context_uri": album, "offset": {"uri": track_uri}})
        if number > 0:
            bodies.append({"context_uri": album, "offset": {"position": number - 1}})
    bodies.append({"uris": [track_uri]})
    for body in bodies:
        if position_ms and position_ms > 0:
            body["position_ms"] = int(position_ms)
        try:
            _start_playback(session, body)
            return
        except SpotifyError as exc:
            if body is bodies[-1] or exc.status != 400:
                raise


def _start_liked_songs(session: Session) -> None:
    """Start the Liked Songs collection context (needs no prior playback)."""
    uid = (session.request("GET", "/me") or {}).get("id")
    if not uid:
        raise PlanError("could not resolve your user id for liked songs")
    _start_playback(session, {"context_uri": f"spotify:user:{uid}:collection"})


def _resume_playback(session: Session) -> str:
    """`play`: resume Spotify's current context; start tracks if there is none.

    A plain resume (PUT /me/player/play with no body) is Spotify's own play
    button: the queue, the context and autoplay stay exactly as Spotify has
    them. Two cases leave it with nothing to resume, and then - only then -
    Curator starts playback itself so the play button is never a dead press:
      * a paused track with NO context (left over from a bare single-track
        play): it is resumed inside its album, so Spotify carries on after it;
      * nothing playing at all (the queue ran out, or Spotify has no session):
        Liked Songs is started as a real context, which Spotify autoplays on.

    Every path ends by reading /me/player back: the line gets its ✓ only when
    is_playing is true. Spotify sometimes answers the resume with 204 and plays
    nothing (another device took the session, the desktop app was mid-pause) -
    that used to show "Play" over silence. Now it retries the explicit way (the
    paused track inside its album) and, if still nothing plays, says so with ✗.
    """
    state = _player_state(session)
    item = state.get("item") or {}
    uri = item.get("uri") or ""
    context = (state.get("context") or {}).get("uri") or ""
    progress = int(state.get("progress_ms") or 0)
    if uri and not context:
        try:
            _play_one_track(session, uri, position_ms=progress)
            if _settles(lambda: _is_playing(session)):
                return _mark("play", True)
        except SpotifyError:
            pass                        # fall through to the plain resume
    try:
        _player_write(session, "PUT", "/me/player/play")
    except SpotifyError as exc:
        if exc.status != 404:
            raise
        _start_playback(session, {})
    if _settles(lambda: _is_playing(session)):
        return _mark("play", True)
    # Accepted, but nothing is playing: retry explicitly once. A paused context
    # is resumed inside its album (never replaced - its queue/autoplay stay).
    if uri:
        try:
            _play_one_track(session, uri, position_ms=progress)
            if _settles(lambda: _is_playing(session)):
                return _mark("play", True)
        except SpotifyError:
            pass
        return _mark("play", False)
    # Nothing was playing and resuming started nothing: give Spotify a real
    # context to play. Liked Songs keeps going and autoplays when it ends.
    try:
        _start_liked_songs(session)
    except (SpotifyError, PlanError):
        return _mark("play", False)
    return _mark("play - nothing was playing, so started liked songs",
                 _settles(lambda: _is_playing(session)))


def _set_volume(session: Session, target: int) -> str:
    target = max(0, min(100, int(target)))
    _player_write(session, "PUT", "/me/player/volume", params={"volume_percent": target})
    return _mark(f"volume {target}%",
                 _settles(lambda: _device_volume(session) == target))


def _do(action: str, session: Session, amount: int = 10) -> str:
    if action == "play":
        # Resume Spotify's context; start tracks when there is nothing to resume
        # (the play button must never be a dead press - see _resume_playback).
        return _resume_playback(session)
    if action == "pause":
        _player_write(session, "PUT", "/me/player/pause")
        return _mark("pause", _settles(lambda: not _is_playing(session)))
    if action in ("next", "prev"):
        before = _player_state(session)
        before_uri = (before.get("item") or {}).get("uri") or ""
        before_ms = int(before.get("progress_ms") or 0)
        if action == "next":
            _player_write(session, "POST", "/me/player/next")
        else:
            try:
                _player_write(session, "POST", "/me/player/previous")
            except SpotifyError as exc:
                if getattr(exc, "status", 0) == 403:
                    raise PlanError("Spotify won't go back from here - this is the start "
                                    "of the playlist, or a single track was played") from exc
                raise

        def moved() -> bool:
            state = _player_state(session)
            uri = (state.get("item") or {}).get("uri") or ""
            now_ms = int(state.get("progress_ms") or 0)
            # a new track, or the same one restarted (repeat-one / one-track context)
            return (uri != before_uri or now_ms + 500 < before_ms
                    or (now_ms < 1500 <= before_ms))

        return _mark("next track" if action == "next" else "previous track",
                     _settles(moved))
    if action == "replay":
        # Restart the track that is playing. The GUI first tries the previous song it
        # remembers; the CLI has no session memory, so there replay = from the top.
        _player_write(session, "PUT", "/me/player/seek", params={"position_ms": 0})
        return _mark("replaying this track from the start",
                     _settles(lambda: int(_player_state(session).get("progress_ms") or 0)
                              < 1500))
    if action in ("like", "unlike"):
        _, item = _current(session)
        return _set_liked(session, item, action == "like")
    if action in ("volup", "voldown"):
        state, _ = _current(session)
        current = int((state.get("device") or {}).get("volume_percent") or 50)
        return _set_volume(session, current + amount if action == "volup" else current - amount)
    if action == "skipqueued":
        return _skip_queued(session)
    if action in ("shuffleon", "shuffleoff"):
        on = action == "shuffleon"
        _player_write(session, "PUT", "/me/player/shuffle",
                      params={"state": "true" if on else "false"})
        return _mark("shuffle " + ("on" if on else "off"),
                     _settles(lambda: bool(_player_state(session).get("shuffle_state")) == on))
    raise PlanError(f"unknown action {action!r}")


def _simple(action: str):
    def run(args: argparse.Namespace, session: Session) -> int:
        print(_do(action, session))
        return 0

    return run


def cmd_player(args: argparse.Namespace, session: Session) -> int:
    state, item = _current(session)
    if not state:
        print("No active device. Open Spotify somewhere and start playback.")
        return 0
    device = state.get("device") or {}
    if not item:
        print(f"Idle on {device.get('name')} ({device.get('type')})")
        return 0
    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []))
    progress = int(state.get("progress_ms") or 0)
    total = int(item.get("duration_ms") or 0)
    state_word = "playing" if state.get("is_playing") else "paused"
    state_paint = ok if state.get("is_playing") else warn
    print()
    print(f"  {accent('●')}  {value(item.get('name'))}  {muted('·')}  {muted(artists)}")
    print(
        f"     {value(_mmss(progress) + ' / ' + _mmss(total))}  {state_paint(state_word)}"
        f"  {muted('·')}  {value(str(device.get('volume_percent')) + '%')} {muted('vol')}"
        f"  {muted('·')}  {muted(str(device.get('name')))}"
    )
    print()
    return 0


def cmd_like(args: argparse.Namespace, session: Session) -> int:
    print(_do("unlike" if args.remove else "like", session))
    return 0


def cmd_volume(args: argparse.Namespace, session: Session) -> int:
    if args.set is not None:
        print(_set_volume(session, args.set))
    else:
        print(_do("voldown" if args.down else "volup", session))
    return 0


def cmd_shuffle(args: argparse.Namespace, session: Session) -> int:
    print(_do("shuffleon" if args.state.lower() == "on" else "shuffleoff", session))
    return 0


# Speech arrives as words ("mix twelve [SONG]"), typing as digits ("mix 12
# [SONG]"), and the amount may come before or after the song. Both are read here.
NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}


def _take_number(tokens: list[str]) -> int:
    """Pop a leading number from `tokens` - digits or spoken words. 0 if none.

    Handles "12", "twelve" and "twenty five" (a tens word followed by a unit).
    """
    if not tokens:
        return 0
    head = tokens[0]
    if head.isdigit():
        tokens.pop(0)
        return int(head)
    value = NUMBER_WORDS.get(head, 0)
    if not value:
        return 0
    tokens.pop(0)
    if value >= 20 and value % 10 == 0 and tokens:
        unit = NUMBER_WORDS.get(tokens[0], 0)
        if 1 <= unit <= 9:
            tokens.pop(0)
            value += unit
    return value


def _match_phrase(text: str) -> Optional[str]:
    """Find a command anywhere in the utterance.

    Recognition often prefixes garbage ("ququeue iqueue [SONG] by [ARTIST]").
    We normalise, then look for the last usable match of each argument-taking
    pattern, because the later occurrence is the clean one.
    """
    heard = " ".join(str(text).lower().split()).strip(" .,!?;:")
    if not heard:
        return None
    # Safety net behind STT_PROMPT: Whisper writes a leading "queue" as "q",
    # "q-" or "cue" ("Q-artist [ARTIST]"). Only rewritten at the start, so a
    # song genuinely called "Q" in the middle of a phrase is left alone.
    heard = re.sub(r"^(?:queue|que|cue|q)[\s,\-:]+(?=\S)", "queue ", heard)

    if re.fullmatch(r"(?:system commands?|commands|show commands|list commands|help)", heard):
        return "help"

    def after(keyword: str) -> Optional[str]:
        """Argument after the LAST occurrence of a keyword that is followed by a space.

        The trailing space matters: it stops "play" matching inside "playing",
        while still allowing a garbled prefix like "ququeue".
        """
        found = list(re.finditer(rf"{re.escape(keyword)}\s+", heard))
        if not found:
            return None
        rest = heard[found[-1].end():].strip(" .,!?:;")
        return rest or None

    # mix / undo / history: distinct words, matched before the play rules. A
    # playlist actually called "mix tape" is only at risk when the phrase starts
    # with "mix", which is the trade the command makes.
    started = re.match(r"^mix\s+(.+)$", heard)
    if started:
        # "mix 20 [SONG]" - the amount comes right after the word mix.
        # "mix [SONG] 20" (older form) and "mix 20 [SONG] queue" also work.
        tokens = started.group(1).split()
        # Queue is the default: a playlist created here can never be made private
        # or deleted with this account's permissions, so "playlist" is opt-in.
        create = bool(tokens) and tokens[-1] in ("playlist", "playlists")
        queue_only = bool(tokens) and tokens[-1] in ("queue", "queued")
        if create or queue_only:
            tokens.pop()
        # amount first ("mix 12 [SONG]"), else amount last ("mix [SONG] 12");
        # a trailing word is only taken as a number when something is left over
        count = _take_number(tokens)
        if not count and len(tokens) > 1:
            count = _take_number(tokens[-1:])
            if count:
                tokens.pop()
        seed = " ".join(tokens).strip()
        if seed:
            payload = seed
            if count:
                payload += f"|{count}"
            payload += "|playlist" if create else "|queue"
            return f"mix:{payload}"
        return None
    if re.fullmatch(r"(?:clear|empty)\s+(?:the\s+)?queue", heard):
        return "clearqueue"
    if re.search(r"\bundo\b", heard):
        return "undo"
    if re.search(r"\b(?:history|what did i play|what have i played|played today|recent plays)\b",
                 heard):
        return "history"
    # "play song X" is explicit; check it before the replay phrases so a track
    # called "Replay" still plays: song:replay.
    rest = after("play song")
    if rest:
        return "song:" + rest
    # "replay" alone is the command, but "play replay" asks for that song by name.
    if re.search(r"(?<!play )\breplay\b|\b(?:play last|last song|play it again|play that again)\b",
                 heard):
        return "replay"

    rest = after("queue")
    if rest:
        rest = re.sub(r"^song\s+", "", rest).strip()
        for kind in ("playlist", "artist"):
            if rest.lower().startswith(kind + " "):
                target = rest[len(kind):].strip()
                if target:
                    return f"queue{kind}:" + target
        if rest:
            return "queue:" + rest

    for kind in ("album", "artist"):
        rest = after(f"play {kind}")
        if rest:
            return f"{kind}:{rest}"

    rest = after("play")
    if rest and not re.match(r"^(song|album|artist)\b", rest):
        return "play:" + rest

    volumes = re.findall(r"volume\s+(\d{1,3})\b", heard)
    if volumes:
        return f"volset:{volumes[-1]}"

    for pattern, sign, default in (
        (r"(?:skip ahead|fast forward|forward)\s*(\d+)?", "+", 30),
        (r"(?:go back|rewind)\s*(\d+)?", "-", 15),
    ):
        found = re.findall(pattern, heard)
        if found:
            return f"seek:{sign}{found[-1] or default}"

    repeats = re.findall(r"repeat\s+(on|off|song|track|all)\b", heard)
    if repeats:
        last = repeats[-1]
        return "repeat:" + ("track" if last in ("song", "track") else last)

    if re.search(r"\b(?:restart|start over)\b", heard):
        return "seek:0"
    if re.search(r"\bmute\b", heard) and not re.search(r"\bunmute\b", heard):
        return "mute:1"
    if re.search(r"\bunmute\b", heard):
        return "mute:0"
    if re.search(r"\b(?:system commands?|commands|help)\b", heard):
        return "help"
    # plain commands: longest phrase wins, matched on word boundaries anywhere
    for phrase, action in sorted(VOICE_MAP.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(phrase)}\b", heard):
            return action
    return None


_COLLECTION = {"data": None, "liked": {}, "rank": {}, "mtime": 0.0,
               "index": None, "bigrams": None}
_COLLECTION_LOCK = threading.Lock()


class _CollectionEntry:
    """One library track with its normalized search forms precomputed once."""

    __slots__ = ("uri", "label", "title_norm", "variants", "label_tokens", "bigrams")

    def __init__(self, uri: str, label: str, title_norm: str, variants: tuple,
                 label_tokens: frozenset, bigrams: frozenset):
        self.uri = uri
        self.label = label
        self.title_norm = title_norm
        self.variants = variants
        self.label_tokens = label_tokens
        self.bigrams = bigrams


def _build_collection_index(tracks: dict) -> list:
    """Normalize every track once; scanning 15k songs per request cost 300-750 ms."""
    entries: list = []
    for uri, rec in tracks.items():
        if not uri.startswith("spotify:track:"):
            continue
        title = str(rec.get("title") or "")
        artists = ", ".join(str(a) for a in (rec.get("artists") or []))
        label = f"{title} \u2014 {artists}" if artists else title
        title_n = _norm(title)
        artists_n = _norm(artists)
        album_n = _norm(rec.get("album") or "")
        label_n = _norm(label)
        variants = tuple({v for v in (
            label_n,
            f"{artists_n} {title_n}".strip(),
            f"{title_n} {artists_n}".strip(),
            title_n,
            album_n,
        ) if v})
        entries.append(_CollectionEntry(
            uri=uri, label=label, title_norm=title_n, variants=variants,
            label_tokens=frozenset(label_n.split()),
            bigrams=frozenset(title_n[i:i + 2] for i in range(len(title_n) - 1)),
        ))
    return entries


def _collection_tracks() -> dict:
    """The cached snapshot of the user's own tracks, reloaded when it changes."""
    path = HERE / "snapshots" / "collection.json"
    try:
        stamp = path.stat().st_mtime
    except OSError:
        with _COLLECTION_LOCK:
            _COLLECTION.update({"data": None, "liked": {}, "rank": {}, "mtime": 0.0,
                                "index": None, "bigrams": None})
        return {}
    with _COLLECTION_LOCK:
        if _COLLECTION["data"] is None or _COLLECTION["mtime"] != stamp:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return _COLLECTION["data"] or {}
            _COLLECTION["data"] = payload.get("tracks") or {}
            _COLLECTION["liked"] = payload.get("liked") or {}
            _COLLECTION["rank"] = {
                u: i for i, u in enumerate(payload.get("top_tracks") or [], 1)
            }
            _COLLECTION["mtime"] = stamp
            _COLLECTION["index"] = None
            _COLLECTION["bigrams"] = None
        return _COLLECTION["data"] or {}


def _collection_index() -> list:
    """The cached normalized library index; rebuilt only when the snapshot changes."""
    _collection_tracks()
    with _COLLECTION_LOCK:
        index = _COLLECTION["index"]
        if index is None:
            index = _build_collection_index(_COLLECTION["data"] or {})
            _COLLECTION["index"] = index
            _COLLECTION["bigrams"] = None
        return index


def warm_collection_index() -> int:
    """Build the library search cache off the UI thread so the first play is fast."""
    return len(_collection_index())


FUZZY_MIN = 0.78      # a title this close (0-1) can be a misheard request
FUZZY_MARGIN = 0.02   # ...but only if no *other* title is nearly as close


def _fuzzy_collection_lookup(query: str, entries: list) -> Optional[tuple[str, str]]:
    """Closest title in the library when no word of the request matches at all.

    Recognition writes "[SONG]" as "[MISHEARD SONG]"; not one token of that appears in
    "[SONG]", so the exact scorer returns nothing while the titles differ by a
    single letter. Only a clear winner is accepted: if a *different* title lands
    within FUZZY_MARGIN of the best, the request is treated as ambiguous rather
    than quietly playing the wrong song.

    A shared-bigram index narrows the 15k-title scan to a few hundred candidates
    before SequenceMatcher runs, so the fallback is ~15 ms instead of ~450 ms.
    """
    q = _norm(query)
    if len(q) < 4 or not entries:
        return None
    with _COLLECTION_LOCK:
        bigrams = _COLLECTION["bigrams"]
        if bigrams is None:
            bigrams = {}
            for position, entry in enumerate(entries):
                for bigram in entry.bigrams:
                    bigrams.setdefault(bigram, []).append(position)
            _COLLECTION["bigrams"] = bigrams
    candidate_ids: set = set()
    for position in range(len(q) - 1):
        candidate_ids.update(bigrams.get(q[position:position + 2], ()))
    if not candidate_ids:
        return None
    max_diff = max(3, len(q) // 2)
    scored: list[tuple[float, _CollectionEntry]] = []
    for position in candidate_ids:
        entry = entries[position]
        if not entry.title_norm or abs(len(entry.title_norm) - len(q)) > max_diff:
            continue
        scored.append((difflib.SequenceMatcher(None, q, entry.title_norm).ratio(), entry))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_ratio = scored[0][0]
    if best_ratio < FUZZY_MIN:
        return None
    winner = scored[0][1].title_norm

    def same_song(entry: _CollectionEntry) -> bool:
        """Same title, allowing a qualified variant ("[SONG] (from …)")."""
        title = entry.title_norm
        return title == winner or title.startswith(winner)

    if any(ratio >= best_ratio - FUZZY_MARGIN and not same_song(entry)
           for ratio, entry in scored):
        return None                    # a different song is just as close
    # A qualified variant ("[SONG] (from …)") is longer than the fuzzy query,
    # so it may be outside the length-prefiltered candidates yet still the same
    # song; collect every copy of the winning title before taste picks one.
    tied = [(entry.uri, entry.label) for entry in entries if same_song(entry)]
    # same song, several copies: prefer one they liked, then the most played
    liked, rank = _COLLECTION["liked"], _COLLECTION["rank"]
    tied.sort(key=lambda item: (item[0] not in liked, rank.get(item[0], 10 ** 6)))
    return tied[0]


def _score_entry(query_norm: str, entry: _CollectionEntry) -> int:
    """score_match() against a pre-normalized library entry (same 3/2/1 scale)."""
    if not query_norm:
        return 0
    if query_norm in entry.variants:
        return 3
    if any(variant.startswith(query_norm) for variant in entry.variants):
        return 2
    if any(query_norm in variant for variant in entry.variants):
        return 2
    tokens = set(query_norm.split())
    if tokens and tokens <= entry.label_tokens:
        return 1
    return 0


def _collection_lookup(text: str, fuzzy: bool = False) -> Optional[tuple[str, str]]:
    """Find one song in the user's own library. Returns (uri, label) or None.

    `fuzzy` is only set for explicit "play/queue <song>" requests: there a near
    miss is worth correcting, while for a stray phrase it would be guessing.

    Recognition mangles titles; matching against the library is far more
    forgiving than a raw catalog search, and it can only offer songs the user
    already has.
    """
    query = str(text).strip()
    if len(query) < 4 or query.lower() in {"the", "and", "this", "that", "play", "what", "with"}:
        return None
    entries = _collection_index()
    if not entries:
        return None
    query_norm = _norm(query)
    best_score = 0
    best: Optional[tuple[str, str]] = None
    rivals: list[tuple[str, str, int]] = []
    for entry in entries:
        score = _score_entry(query_norm, entry)
        if score > best_score:
            best_score, best = score, (entry.uri, entry.label)
        if score >= 1:      # keep weak matches: taste-based tie-breaks can lift them
            rivals.append((entry.uri, entry.label, score))
    if best_score < 1 or not best:
        return _fuzzy_collection_lookup(query, entries) if fuzzy else None
    if fuzzy and best_score < 3:
        # An explicit song request that only matched loosely. A substring hit
        # ("[MISHEARD SONG]" inside "[SONG]") is worse evidence than the library's
        # own nearest title ("[SONG]"), so the fuzzy guess wins when it has one.
        guessed = _fuzzy_collection_lookup(query, entries)
        if guessed:
            return guessed

    # Near-equal is common ("[SONG]" vs "[SONG] (from [SOUNDTRACK]…)"). Keep
    # everything within one point of the best and let taste break the tie.
    close = [(u, label) for u, label, score in rivals if score >= best_score - 1]
    if len(close) == 1:
        return close[0]
    rivals = close

    # several equally good matches: prefer one they liked, then the most played
    liked = _COLLECTION["liked"]
    rank = _COLLECTION["rank"]
    finals = [r for r in rivals if r[0] in liked] or rivals

    # "[SONG] [ARTIST]": count how many words of the request appear in the label
    tokens = set(query.lower().split())

    def overlap(item: tuple[str, str]) -> int:
        return sum(1 for token in tokens if token in item[1].lower())

    best_overlap = max(overlap(r) for r in finals)
    top = [r for r in finals if overlap(r) == best_overlap]
    if len(top) == 1:
        return top[0]
    finals = top

    ranked = sorted(finals, key=lambda r: rank.get(r[0], 10 ** 6))
    if len(ranked) == 1 or rank.get(ranked[0][0], 10 ** 6) < rank.get(ranked[1][0], 10 ** 6):
        return ranked[0]
    return None  # genuinely ambiguous: better to ask than guess


def _playlist_index(session: Session) -> list:
    pairs, seen = [], set()
    for pl in list_playlists(session):
        pid, name = pl.get("id"), pl.get("name")
        if pid and name and pid not in seen:
            seen.add(pid)
            pairs.append((name, pid))
    return pairs


def _refresh_voice_phrases(session: Session) -> int:
    """Write the playlist names the listener should be able to hear."""
    pairs = _playlist_index(session)
    PLAYLIST_CACHE.parent.mkdir(parents=True, exist_ok=True)
    PLAYLIST_CACHE.write_text(
        json.dumps([{"name": n, "id": i} for n, i in pairs], ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    VOICE_PHRASES_FILE.write_text("\n".join(n for n, _ in pairs), encoding="utf-8")
    return len(pairs)


def _play_named(session: Session, wanted: str) -> str:
    target = " ".join(wanted.lower().split())
    if target in ("liked songs", "liked", "likes", "my liked songs"):
        _start_liked_songs(session)
        return _started(session, "playing liked songs")

    pairs: list = []
    if PLAYLIST_CACHE.exists():
        try:
            pairs = [(p["name"], p["id"]) for p in json.loads(PLAYLIST_CACHE.read_text(encoding="utf-8"))]
        except (json.JSONDecodeError, KeyError):
            pairs = []
    if not pairs:
        pairs = _playlist_index(session)

    exact = [p for p in pairs if p[0].casefold() == target]
    partial = [p for p in pairs if target in p[0].casefold()]
    pick = exact[0] if exact else (partial[0] if len(partial) == 1 else None)
    if pick:
        _start_playback(session, {"context_uri": f"spotify:playlist:{pick[1]}"})
        return _started(session, f"playing {pick[0]}")

    # their own library first: faster and only offers songs they have. A near
    # miss is corrected here ("[MISHEARD SONG]" -> "[SONG]") because the request was
    # explicitly a song name.
    found = _collection_lookup(wanted, fuzzy=True)
    if found:
        uri, label = found
        _play_one_track(session, uri)
        return _started(session, f"playing {label}")

    # otherwise a catalog search ("play [SONG]" for a song not in the library)
    try:
        track = search_track(session, wanted)
    except PlanError as exc:
        raise PlanError(f"no playlist or track matched {wanted!r}") from exc
    _play_one_track(session, track.uri, track.album_uri, track.track_number)
    return _started(session, f"playing {track.label}")


def _play_song(session: Session, query: str) -> str:
    track = search_track(session, query)
    _play_one_track(session, track.uri, track.album_uri, track.track_number)
    return _started(session, f"playing {track.label}")


QUEUE_CONTEXT_LIMIT = 20        # tracks added when queueing a playlist/artist
SEARCH_PAGE_MAX = 10           # this account's /search rejects limit > 10


def _queue_uris(session: Session, uris: list) -> list:
    """Add tracks one at a time - Spotify's queue endpoint takes a single URI.

    Returns the URIs that were accepted and records them as the last queued
    batch, so `undo` knows exactly what a queue command added.
    """
    device = None
    added: list = []
    for uri in uris:
        try:
            session.request("POST", "/me/player/queue", params={"uri": uri})
        except SpotifyError as exc:
            if exc.status != 404:
                raise
            if device is None:
                device = _first_device(session) or ""
            if not device:
                raise PlanError(
                    "no Spotify device is available - open Spotify on a device first"
                ) from exc
            session.request("POST", "/me/player/queue", params={"uri": uri, "device_id": device})
        added.append(uri)
    _LAST_QUEUED["batch"] = list(added)
    return added


def _own_playlist(name: str) -> "tuple[str, str] | None":
    """Match a name against the user's own cached playlists before searching."""
    target = " ".join(str(name).lower().split())
    if not PLAYLIST_CACHE.exists():
        return None
    try:
        pairs = [(p["name"], p["id"]) for p in json.loads(PLAYLIST_CACHE.read_text(encoding="utf-8"))]
    except (OSError, json.JSONDecodeError, KeyError):
        return None
    exact = [p for p in pairs if p[0].casefold() == target]
    if exact:
        return exact[0]
    partial = [p for p in pairs if target in p[0].casefold()]
    return partial[0] if len(partial) == 1 else None


def _search_track_uris(session: Session, query: str, limit: int) -> list:
    """Page through /search for track URIs; each request caps at SEARCH_PAGE_MAX."""
    uris: list = []
    offset = 0
    while len(uris) < limit:
        page_size = min(SEARCH_PAGE_MAX, limit - len(uris))
        page = session.request("GET", "/search",
                               params={"q": query, "type": "track",
                                       "limit": page_size, "offset": offset})
        items = (page.get("tracks") or {}).get("items") or []
        if not items:
            break
        uris += [track.get("uri") for track in items]
        offset += len(items)
        if len(items) < page_size:
            break
    return uris


def _queue_context(session: Session, kind: str, name: str) -> str:
    """Queue the first tracks of a playlist or an artist.

    Spotify has no context queue, so this resolves the context to tracks and
    adds them individually, capped by QUEUE_CONTEXT_LIMIT.
    """
    if kind == "playlist":
        own = _own_playlist(name)
        if own:
            found = {"id": own[1], "name": own[0]}
        else:
            page = session.request("GET", "/search",
                                   params={"q": name, "type": "playlist", "limit": 1})
            items = (page.get("playlists") or {}).get("items") or []
            if not items:
                raise PlanError(f"no playlist matched {name!r}")
            found = items[0]
        try:
            # /tracks was retired - this endpoint is /items, and the row holds
            # `item` rather than `track` now.
            listing = session.request("GET", f"/playlists/{found['id']}/items",
                                      params={"limit": QUEUE_CONTEXT_LIMIT}) or {}
        except SpotifyError as exc:
            if exc.status in (403, 404):
                raise PlanError(f"can't read the playlist {found.get('name')!r}") from exc
            raise
        uris = [((row.get("item") or row.get("track") or {}).get("uri"))
                for row in (listing.get("items") or [])]
        label = f"playlist {found.get('name')}"
    else:
        uris = _search_track_uris(session, f'artist:"{name}"', QUEUE_CONTEXT_LIMIT)
        label = f"artist {name}"

    uris = [u for u in uris if isinstance(u, str) and u.startswith("spotify:track:")]
    if not uris:
        raise PlanError(f"nothing playable found for {label}")
    if _start_or_queue(session, uris):
        return _started(session, f"nothing was playing - started {label} ({len(uris)} songs)")
    return _mark(f"queued {len(uris)} from {label}",
                 _settles(lambda: uris[-1] in _queued_uris(session)))


_LAST_QUEUED = {"uri": None, "label": None, "batch": []}


def _start_or_queue(session: Session, uris: list) -> Optional[str]:
    """Queue tracks after what is playing; when nothing is playing, start them.

    `POST /me/player/queue` adds to the queue of what is already playing - with
    the player idle the item would sit in a queue that never runs. So then the
    first track is started (inside its album context, so Spotify keeps playing
    after it) and the rest are queued behind it. Returns the URI that was
    started, or None when everything was queued as usual.
    """
    if not uris:
        return None
    state = session.request("GET", "/me/player") or {}
    if (state.get("item") or {}).get("uri"):
        _queue_uris(session, uris)
        return None
    first, rest = uris[0], uris[1:]
    _play_one_track(session, first)
    if rest:
        _queue_uris(session, rest)
    _LAST_QUEUED.update(uri=first, label=None, batch=list(uris))
    return first


def _queue_song(session: Session, query: str) -> str:
    track = search_track(session, query)
    state = session.request("GET", "/me/player") or {}
    if not (state.get("item") or {}).get("uri"):
        # Nothing is playing, so there is no queue to add to: start the song in
        # its album context instead - Spotify keeps playing after it.
        _play_one_track(session, track.uri, track.album_uri, track.track_number)
        _LAST_QUEUED.update(uri=track.uri, label=track.label, batch=[track.uri])
        return _started(session, f"nothing was playing - started {track.label}")
    try:
        session.request("POST", "/me/player/queue", params={"uri": track.uri})
    except SpotifyError as exc:
        if exc.status != 404:
            raise
        device = _first_device(session)
        if not device:
            raise PlanError("no Spotify device is available - open Spotify on a device first") from exc
        session.request("POST", "/me/player/queue", params={"uri": track.uri, "device_id": device})
    _LAST_QUEUED["uri"] = track.uri
    _LAST_QUEUED["label"] = track.label
    _LAST_QUEUED["batch"] = [track.uri]
    return _mark(f"queued {track.label}",
                 _settles(lambda: track.uri in _queued_uris(session)))


def _skip_queued(session: Session) -> str:
    """Skip the track the curator queued - but only once it is the one playing.

    Spotify exposes no way to delete a queued item, and skipping early would
    consume whatever is playing instead. So this refuses unless that exact
    track is current.
    """
    uri = _LAST_QUEUED.get("uri")
    label = _LAST_QUEUED.get("label") or "that track"
    if not uri:
        raise PlanError("nothing has been queued by the curator yet")
    state = session.request("GET", "/me/player") or {}
    current = (state.get("item") or {}).get("uri")
    if current != uri:
        raise PlanError(
            f"{label} is still queued - Spotify has no API to remove it; "
            "delete it in the queue panel"
        )
    _player_write(session, "POST", "/me/player/next")
    return _mark(f"skipped {label}",
                 _settles(lambda: ((_player_state(session).get("item") or {})
                                   .get("uri") or "") != uri))


def _seek(session: Session, delta_ms: int) -> str:
    state = _player_state(session)
    position = int(state.get("progress_ms") or 0)
    # 0 means "restart" (the matcher sends seek:0 for restart / start over); an
    # offset of 0 would otherwise leave the track exactly where it was.
    target = 0 if delta_ms == 0 else max(0, position + delta_ms)
    _player_write(session, "PUT", "/me/player/seek", params={"position_ms": target})

    def landed() -> bool:
        # playback keeps running, so allow 2 s of drift (and a clamp at the end)
        return abs(int(_player_state(session).get("progress_ms") or 0) - target) <= 2000

    return _mark(f"at {_mmss(target)}", _settles(landed))


def _repeat(session: Session, mode: str) -> str:
    _player_write(session, "PUT", "/me/player/repeat", params={"state": mode})
    return _mark(f"repeat {mode}",
                 _settles(lambda: str(_player_state(session).get("repeat_state") or "") == mode))


_LAST_VOLUME = {"value": 60}


def _mute(session: Session, on: bool) -> str:
    state = session.request("GET", "/me/player") or {}
    current = int((state.get("device") or {}).get("volume_percent") or 50)
    if on:
        if current > 0:
            _LAST_VOLUME["value"] = current
        return _set_volume(session, 0)
    return _set_volume(session, _LAST_VOLUME["value"] or 50)


def _play_context_search(session: Session, kind: str, name: str) -> str:
    page = session.request("GET", "/search", params={"q": name, "type": kind, "limit": 1})
    items = (page.get(f"{kind}s") or {}).get("items") or []
    if not items:
        raise PlanError(f"no {kind} matched {name!r}")
    found = items[0]
    _start_playback(session, {"context_uri": found["uri"]})
    return _started(session, f"playing {kind} {found.get('name')}")


_JOB_HANDLE = None
_JOB_K32 = None


def _listener_job():
    """A job object that kills the listener when this process dies.

    Without it, a crash or a closed console leaves `listen.ps1` running and
    holding the microphone, which makes every later session silent.
    """
    global _JOB_HANDLE, _JOB_K32
    if _JOB_HANDLE is not None:
        return _JOB_HANDLE, _JOB_K32
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class BASIC_LIMITS(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED_LIMITS(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC_LIMITS),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None, k32
    info = EXTENDED_LIMITS()
    info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    _JOB_HANDLE, _JOB_K32 = job, k32
    return job, k32


def _attach_to_job(proc: subprocess.Popen) -> None:
    try:
        job, k32 = _listener_job()
        if job:
            k32.AssignProcessToJobObject(job, int(proc._handle))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        pass


def _start_listener(
    device: int = 2,
    auto: bool = True,
    control: Optional[Path] = None,
    threshold: int = 900,
    silence_ms: int = 450,
    min_speech_ms: int = 150,     # one syllable ("play") is ~200-250 ms
    buffer_seconds: int = 8,
    emit_wav: bool = False,
) -> subprocess.Popen:
    """Start the Python listener. It reaches READY in ~140 ms and keeps a pre-roll.

    The old PowerShell listener is gone: nothing ever used its trigger-file mode,
    and the Python one covers push-to-talk and voice-activity detection.
    """
    if not LISTENER_PY.exists():
        raise PlanError(f"missing {LISTENER_PY.name}")
    args = [sys.executable, str(LISTENER_PY), "--device", str(device),
            "--seconds", str(buffer_seconds), "--threshold", str(threshold),
            "--silence-ms", str(silence_ms), "--min-speech-ms", str(min_speech_ms)]
    if auto:
        args.append("--auto")
    if control:
        args += ["--control", str(control)]
    if emit_wav:
        args.append("--emit-wav")
    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,      # surface listener errors instead of losing them
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    _attach_to_job(proc)
    return proc


# --------------------------------------------------------------------------- #
# Mixes, history, undo, skips
# --------------------------------------------------------------------------- #

SKIPS_PATH = HERE / "snapshots" / "skips.jsonl"


def _read_log(path: Path) -> list[dict]:
    """Every parsable row of a jsonl log; bad lines are skipped, not fatal."""
    if not path.exists():
        return []
    rows: list[dict] = []
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return rows


def recent_plays(limit: int = 8) -> list[dict]:
    """Newest entries from the local play log (written by `sync`)."""
    return _read_log(PLAYS_PATH)[-limit:][::-1]


def describe_play(row: dict) -> str:
    """One 'HH:MM  title - artist' line for the history list."""
    stamp = str(row.get("end_time") or "")[11:16]
    artists = ", ".join(row.get("artists") or [])
    title = row.get("title") or "?"
    return f"{stamp}  {title} - {artists}" if artists else f"{stamp}  {title}"


def log_skip(entry: dict) -> None:
    """Record a track the user abandoned well before its end."""
    try:
        SKIPS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with SKIPS_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def skip_report(limit: int = 10) -> list[str]:
    """Lines like '4 skips / 9 plays - Title - Artist', worst offenders first."""
    skips: dict[str, int] = {}
    for row in _read_log(SKIPS_PATH):
        title = str(row.get("title") or "?")
        artists = ", ".join(row.get("artists") or [])
        skips[f"{title} - {artists}" if artists else title] = skips.get(
            f"{title} - {artists}" if artists else title, 0) + 1
    plays: dict[str, int] = {}
    for row in _read_log(PLAYS_PATH):
        title = str(row.get("title") or "?")
        artists = ", ".join(row.get("artists") or [])
        plays[f"{title} - {artists}" if artists else title] = plays.get(
            f"{title} - {artists}" if artists else title, 0) + 1
    ranked = sorted(skips.items(), key=lambda pair: (-pair[1], -plays.get(pair[0], 0)))
    return [f"{count} skips / {plays.get(label, 0)} plays - {label}"
            for label, count in ranked[:limit]]


def _me_id(session: Session) -> str:
    """The account id, needed to create a playlist. Cached on the session."""
    cached = getattr(session, "_me_id", "")
    if cached:
        return cached
    me = session.request("GET", "/me") or {}
    user = str(me.get("id") or "")
    setattr(session, "_me_id", user)
    return user


def make_private(session: Session, playlist_id: str) -> bool:
    """Try to flip a new playlist to private, and say whether it actually stuck.

    Spotify ignores `public: false` in the create body, and a follow-up PUT is
    accepted (200) but silently does nothing when the access token's effective
    scopes are narrower than the app requests - which is what happens with a
    token minted before the scopes were added. So this reads the playlist back
    instead of trusting the status code.
    """
    try:
        session.request("PUT", f"/playlists/{playlist_id}", body={"public": False})
        return not bool((session.request("GET", f"/playlists/{playlist_id}") or {}).get("public", True))
    except SpotifyError:
        return False


def _song_key(rec: dict) -> tuple:
    """(normalized title, normalized primary artist) - a song's identity."""
    names = rec.get("artists") or []
    return _norm(rec.get("title") or ""), (_norm(names[0]) if names else "")


def _same_song(a: dict, b: dict) -> bool:
    """True when two library records are the same song to the listener.

    Same normalized title and primary artist. Length is deliberately NOT
    compared: the same recording drifts by a few seconds between releases (a
    compilation or remaster cut), which used to let one song into a mix twice.
    A different version normally says so in its title ("[SONG] (Live)",
    "[SONG] - Remix") and stays its own song, as does another artist's track
    that happens to share the title.
    """
    title, artist = _song_key(a)
    return bool(title) and (title, artist) == _song_key(b)


def mix_candidates(seed_text: str, count: int = 20) -> "tuple[str, list[str]]":
    """(seed title, track uris) for a mix - no API writes, so it can be tested.

    Audio features are not available to this app (Spotify closed them to new
    apps), so similarity comes from what the library already knows: the seed's
    artists first, then whether each candidate is liked, then how often it is
    replayed.

    Every song appears at most once: a library often holds the same song
    several times (album cut, single, deluxe edition - different URIs, same
    title and artist), so those copies collapse to the best-ranked one (liked,
    then most played) and the seed's own copies are never included
    (see `_same_song`). The mix can therefore come back shorter than asked
    when the library has fewer distinct songs to give.
    """
    tracks = _collection_tracks()
    if not tracks:
        raise PlanError("no library snapshot yet - run: py -3 curator.py sync")
    found = _collection_lookup(seed_text, fuzzy=True)
    if not found:
        raise PlanError(f"no song in your library matched {seed_text!r}")
    seed_uri, _label = found
    seed = tracks.get(seed_uri) or {}
    seed_artists = {str(a).casefold() for a in (seed.get("artists") or [])}
    if not seed_artists:
        raise PlanError(f"{seed.get('title') or seed_text} has no artist to build from")

    liked, rank = _COLLECTION["liked"], _COLLECTION["rank"]
    scored: list[tuple[int, bool, int, str]] = []
    for uri, rec in tracks.items():
        if not uri.startswith("spotify:track:") or uri == seed_uri:
            continue
        shared = len({str(a).casefold() for a in (rec.get("artists") or [])} & seed_artists)
        if shared:
            scored.append((shared, uri in liked, -rank.get(uri, 10 ** 6), uri))
    wanted = max(1, min(count, 100))
    scored.sort(reverse=True)
    # One song each. The sort already puts the copy to keep first (liked, then
    # most played), so the first copy `take` sees is the one that goes in; any
    # further copy of that recording, and every copy of the seed song itself,
    # is refused. `taken` starts with the seed record for that reason.
    taken: list[dict] = [seed] if seed else []
    uris: list[str] = []

    def take(uri: str) -> bool:
        rec = tracks.get(uri) or {}
        if len(uris) >= wanted or any(_same_song(rec, other) for other in taken):
            return False
        taken.append(rec)
        uris.append(uri)
        return True

    for *_rest, uri in scored:
        if len(uris) >= wanted:
            break
        take(uri)

    if len(uris) < wanted:
        # Thin by artist? Widen to artists the user actually listens to alongside
        # the seed: whatever shares a playlist (the play log records the context)
        # with any of the seed's artists. No extra API call, and it is real
        # listening behaviour rather than a genre guess.
        contexts = {row.get("context") for row in _read_log(PLAYS_PATH)
                    if row.get("context")
                    and {str(a).casefold() for a in (row.get("artists") or [])} & seed_artists}
        neighbours: dict[str, int] = {}
        if contexts:
            for row in _read_log(PLAYS_PATH):
                if row.get("context") in contexts:
                    for artist in {str(a).casefold() for a in (row.get("artists") or [])}:
                        if artist not in seed_artists:
                            neighbours[artist] = neighbours.get(artist, 0) + 1
        if neighbours:
            extra: list[tuple[int, bool, int, str]] = []
            for uri, rec in tracks.items():
                if not uri.startswith("spotify:track:") or uri == seed_uri:
                    continue
                weight = sum(neighbours.get(str(a).casefold(), 0)
                             for a in (rec.get("artists") or []))
                if weight:
                    extra.append((weight, uri in liked, -rank.get(uri, 10 ** 6), uri))
            extra.sort(reverse=True)
            for *_rest, uri in extra:
                if len(uris) >= wanted:
                    break
                take(uri)

    if len(uris) < wanted:
        # Last resort so the playlist is never a 2-song stub: the user's most
        # played tracks fill the remainder (taste, not the seed's artist).
        filler = sorted((-rank.get(uri, 10 ** 6), uri) for uri in tracks
                        if uri.startswith("spotify:track:") and uri != seed_uri)
        for _score, uri in filler:
            if len(uris) >= wanted:
                break
            take(uri)

    if not uris:
        raise PlanError(f"nothing else by {', '.join(seed.get('artists') or [])} in your library")
    return str(seed.get("title") or seed_text), uris


def build_mix(session: Session, seed_text: str, count: int = 20) -> str:
    """Create the private playlist that mix_candidates() describes."""
    seed_title, uris = mix_candidates(seed_text, count)
    title = f"Mix - {seed_title}"[:90]
    # /me/playlists, not /users/{id}/playlists: Spotify answers the user-scoped
    # form with 403 for this app even though the token carries the modify scopes
    # (verified: /me/playlists created, /users/<id>/playlists 403'd).
    try:
        playlist = session.request("POST", "/me/playlists",
                                   body={"name": title, "public": False,
                                         "description": "Another banger..."}) or {}
    except SpotifyError as exc:
        if getattr(exc, "status", 0) == 403:
            raise PlanError("Spotify refused to create the playlist (403). Check the "
                            "playlist scopes by running: py -3 curator.py login") from exc
        raise
    playlist_id = playlist.get("id")
    if not playlist_id:
        raise PlanError("Spotify did not return the new playlist")
    private = make_private(session, playlist_id)
    try:
        session.request("POST", f"/playlists/{playlist_id}/items", body={"uris": uris})
    except SpotifyError:               # older accounts still expose /tracks
        session.request("POST", f"/playlists/{playlist_id}/tracks", body={"uris": uris})
    # Read the playlist back: ✓ once it reports at least the songs just added.
    # When Spotify does not report a total at all the line stays unmarked.
    total: Optional[int] = None

    def loaded() -> bool:
        nonlocal total
        data = session.request("GET", f"/playlists/{playlist_id}") or {}
        total = next((value for value in ((data.get("tracks") or {}).get("total"),
                                          (data.get("items") or {}).get("total"))
                      if isinstance(value, int)), None)
        return total is not None and total >= len(uris)

    confirmed: Optional[bool] = True if _settles(loaded) else (None if total is None else False)
    if private:
        return _mark(f"made private playlist '{title}' with {len(uris)} songs", confirmed)
    return _mark(f"made '{title}' with {len(uris)} songs - Spotify left it PUBLIC and the "
                 f"token cannot change or delete it (run: py -3 curator.py login)", confirmed)


def queue_mix(session: Session, seed_text: str, count: int = 20) -> str:
    """Queue the same neighbours a mix would use, without creating a playlist.

    Playlists made by this app cannot be edited or deleted afterwards (Spotify
    answers those calls with 403 and ignores `public: false`), so anything the
    user does not want left behind in the account should be queued instead.
    """
    seed_title, uris = mix_candidates(seed_text, count)
    if not uris:
        raise PlanError(f"nothing to queue for {seed_text!r}")
    if _start_or_queue(session, uris):
        return _started(session, f"nothing was playing - started {len(uris)} songs like {seed_title}")
    return _mark(f"queued {len(uris)} songs like {seed_title}",
                 _settles(lambda: uris[-1] in _queued_uris(session)))


def unqueue_tracks(session: Session, uris: list) -> tuple:
    """Undo a queue command as far as Spotify's API allows.

    Spotify has no endpoint to remove a queued item, so what can be done is
    worked out from the live player: a track that is playing right now is
    skipped at once, and one still waiting in the queue is reported back so
    the caller can skip it the moment it starts.

    Returns (skipped_now, still_queued) - both lists of URIs.
    """
    wanted = [u for u in uris if isinstance(u, str) and u]
    if not wanted:
        return [], []
    state = session.request("GET", "/me/player") or {}
    current = (state.get("item") or {}).get("uri")
    queue_state = session.request("GET", "/me/player/queue") or {}
    upcoming = {t.get("uri") for t in (queue_state.get("queue") or []) if t.get("uri")}
    skipped: list = []
    pending: list = []
    if current in wanted:
        _player_write(session, "POST", "/me/player/next")
        skipped.append(current)
    for uri in wanted:
        if uri != current and uri in upcoming:
            pending.append(uri)
    return skipped, pending


def clear_queue(session: Session, limit: int = 25) -> str:
    """Empty the queue by skipping through it.

    Spotify has no clear-queue endpoint, and no API for removing a queued item.
    The only way is to play past them, so this skips one track at a time (capped at
    `limit`) and reports how many it went through.
    """
    state = session.request("GET", "/me/player/queue") or {}
    items = state.get("queue") or []
    if not items:
        return "queue is already empty"
    skipped = 0
    for _ in range(min(len(items), limit)):
        try:
            _player_write(session, "POST", "/me/player/next")
        except SpotifyError:
            break
        skipped += 1
        time.sleep(0.12)          # keep under the player rate limit
    confirmed = _settles(lambda: not _queued_uris(session), tries=3)
    return _mark(f"skipped through {skipped} queued song(s) - Spotify has no clear-queue API",
                 confirmed)


def cmd_skips(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """The songs this listener walks away from most often."""
    rows = skip_report(12)
    if not rows:
        print("  no skips logged yet - the curator records one when a track is")
        print("  abandoned before 85% and the next song starts")
        return 0
    say_title("skips", f"{len(rows)} tracks")
    for row in rows:
        print(f"  {value(row)}")
    return 0


def cmd_backup(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Zip the code so any change can be reverted."""
    note = ""
    if getattr(args, "note", ""):
        note = "-" + re.sub(r"[^A-Za-z0-9_-]+", "", args.note)[:24]
    dest = BACKUP_DIR / f"code-{time.strftime('%Y%m%d-%H%M%S')}{note}.zip"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as bundle:
        for pattern in ("*.py", "*.ps1", "*.md"):
            for path in sorted(HERE.glob(pattern)):
                bundle.write(path, path.name)
                count += 1
    print(f"  {ok('✓')} backup  {value(dest.name)}  {muted(f'{count} files')}")
    return 0


def cmd_rollback(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Restore code from a backup (asks first unless --yes)."""
    archives = sorted(BACKUP_DIR.glob("code-*.zip"))
    if getattr(args, "list", False) or not archives:
        if not archives:
            print("  no code backups yet - run: py -3 curator.py backup")
        for path in archives[-10:]:
            print(f"  {value(path.name)}")
        return 0
    chosen = BACKUP_DIR / args.file if getattr(args, "file", "") else archives[-1]
    if not chosen.exists():
        raise PlanError(f"no such backup: {chosen.name}")
    with zipfile.ZipFile(chosen) as bundle:
        names = [n for n in bundle.namelist() if not n.endswith("/")]
    print(f"  restore {len(names)} files from {value(chosen.name)}?")
    if not getattr(args, "yes", False):
        answer = input("  type yes to overwrite the current code: ").strip().lower()
        if answer not in ("yes", "y"):
            print("  cancelled")
            return 0
    with zipfile.ZipFile(chosen) as bundle:
        bundle.extractall(HERE)
    print(f"  {ok('✓')} restored {len(names)} files")
    return 0


# --------------------------------------------------------------------------- #
# Update - install the newest version from GitHub, keeping everything the user owns
# --------------------------------------------------------------------------- #

ROOT = HERE.parent                     # install root: VERSION, docs and the curator/ folder
UPDATE_FILE = ROOT / "VERSION"
UPDATE_REPO = "PacketL0st/Curator"
UPDATE_BRANCH = "main"
UPDATE_TIMEOUT = 8                     # seconds per request
UPDATE_MAX_BYTES = 20 * 1024 * 1024    # refuse an absurdly large archive
UPDATE_MAX_FILE = 2 * 1024 * 1024      # no single source file is anywhere near this


def app_version() -> str:
    """This build's version, read from VERSION next to the curator folder."""
    try:
        return UPDATE_FILE.read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def _version_tuple(text: str) -> tuple:
    """'v1.2.3' / '1.2' -> (1, 2, 3) / (1, 2); unreadable text -> ()."""
    return tuple(int(part) for part in re.findall(r"\d+", str(text))[:4])


def is_newer_version(remote: str, local: str) -> bool:
    """True only when `remote` is a strictly higher version than `local`."""
    remote_parts = _version_tuple(remote)
    if not remote_parts:
        return False
    return remote_parts > (_version_tuple(local) or (0,))


def _update_headers(token: str = "") -> dict:
    """Request headers; `token` (config.json `github_token`) is only needed while
    the repo is private - a public repo needs no token at all."""
    headers = {"User-Agent": "curator-updater/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _curl_get(url: str, headers: dict, timeout: float) -> bytes:
    """The curl.exe fallback: Windows' own TLS stack and certificate store.

    Headers (the token) go in through stdin, never the command line.
    """
    agent = headers.get("User-Agent", "curator-updater/1.0")
    config = [f'url = "{url}"', "silent", "show-error", "location",
              f"max-time = {int(timeout) + 20}", f"max-filesize = {UPDATE_MAX_BYTES}",
              f'user-agent = "{agent}"']
    for key, value in headers.items():
        if key.lower() != "user-agent":
            config.append(f'header = "{key}: {value}"')
    try:
        result = subprocess.run(["curl.exe", "-K", "-"],
                                input=("\n".join(config) + "\n").encode("utf-8"),
                                capture_output=True, timeout=timeout + 25)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PlanError(f"no TLS trust for GitHub and curl.exe is unavailable: {exc}") from exc
    if result.returncode != 0 or not result.stdout:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PlanError("update download failed: " + (lines[-1] if lines else f"curl exit {result.returncode}"))
    return result.stdout


def _http_get(url: str, headers: dict, timeout: float) -> bytes:
    """GET `url` -> bytes.

    Python's TLS first; if its certificate store rejects a certificate that
    Windows trusts (seen on GitHub's api/codeload hosts when Python's bundled CA
    list lags), retry once through Windows' own curl.exe.
    """
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(UPDATE_MAX_BYTES + 1)
    except urllib.error.HTTPError:
        raise                      # a real HTTP answer (404, 403), not a TLS problem
    except (ssl.SSLError, urllib.error.URLError) as exc:
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            raise
    return _curl_get(url, headers, timeout)


def fetch_latest_version(repo: str = UPDATE_REPO, branch: str = UPDATE_BRANCH,
                         timeout: float = UPDATE_TIMEOUT, token: str = "") -> str:
    """The VERSION file at the top of the update branch (raw.githubusercontent.com)."""
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/VERSION"
    return _http_get(url, _update_headers(token), timeout)[:64].decode("utf-8", "replace").strip()


def check_for_update(repo: str = UPDATE_REPO, branch: str = UPDATE_BRANCH,
                     timeout: float = UPDATE_TIMEOUT, token: str = "") -> Optional[str]:
    """The remote version when it is newer than this build, else None."""
    remote = fetch_latest_version(repo, branch, timeout, token)
    return remote if is_newer_version(remote, app_version()) else None


def download_update(repo: str = UPDATE_REPO, branch: str = UPDATE_BRANCH,
                    timeout: float = UPDATE_TIMEOUT, token: str = "") -> bytes:
    """The newest code: GitHub's zip archive of the branch."""
    if token:      # the API zipball endpoint is the one that accepts private auth
        url = f"https://api.github.com/repos/{repo}/zipball/{branch}"
    else:
        url = f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"
    data = _http_get(url, _update_headers(token), timeout)
    if len(data) > UPDATE_MAX_BYTES:
        raise PlanError("the update archive is unexpectedly large - not installing it")
    return data


# Files an update must never overwrite or delete: everything the user owns.
# The updater only ever writes files that are in the archive AND allowed here;
# nothing outside the archive is touched and nothing is ever deleted.
UPDATE_PROTECTED_FILES = {
    "curator/config.json",                 # settings, Client ID, mic, hold key
    "curator/.curator_token.json",         # Spotify login token
    "curator/.spotify_token.json",         # ...and the pre-rename token name
    "curator/appearance.json",             # the theme
    "curator/toastify-watch.ps1",          # personal launcher script
    "AGENT_NOTES.md",
    ".curator-clean-copy",
}
# Personal folders: an update never writes into them.
UPDATE_PROTECTED_DIRS = ("curator/snapshots/", "curator/backups/")


def update_allows(rel: str) -> bool:
    """May an update write `rel` (a path relative to the install root)?"""
    rel = str(rel).replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    if not rel or rel.startswith("/") or ":" in rel or ".." in rel.split("/"):
        return False
    if rel in UPDATE_PROTECTED_FILES:
        return False
    if rel.startswith(UPDATE_PROTECTED_DIRS):
        return False
    name = rel.rsplit("/", 1)[-1].lower()
    if "token" in name or name == "config.json" or name.endswith((".log", ".wav")):
        return False
    return True


def apply_update_zip(data: bytes, root: Optional[Path] = None) -> list:
    """Write the archive's allowed files over the install; returns what changed.

    User files (config, login token, theme, snapshots, backups, personal edit
    recipes) are skipped by `update_allows`, and nothing is deleted. Each file
    goes to a temp name first and is then swapped in, so a half-written file is
    never left in place of a good one.
    """
    destination = Path(root) if root is not None else ROOT
    try:
        bundle = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PlanError("the update archive is not a valid zip file") from exc
    written = []
    with bundle:
        members = [m for m in bundle.infolist() if not m.is_dir()]
        # GitHub archives wrap everything in one top folder ("Curator-main/...");
        # drop it so archive paths line up with the install root.
        tops = {m.filename.replace("\\", "/").split("/", 1)[0]
                for m in members if "/" in m.filename.replace("\\", "/")}
        prefix = f"{tops.pop()}/" if len(tops) == 1 else ""
        for member in members:
            name = member.filename.replace("\\", "/")
            if prefix and name.startswith(prefix):
                name = name[len(prefix):]
            if not update_allows(name) or member.file_size > UPDATE_MAX_FILE:
                continue
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".updating")
            temp.write_bytes(bundle.read(member))
            os.replace(temp, target)
            written.append(name)
    return written


def apply_update(repo: str = UPDATE_REPO, branch: str = UPDATE_BRANCH,
                 timeout: float = UPDATE_TIMEOUT, root: Optional[Path] = None,
                 token: str = "") -> list:
    """Download the newest code and install it; user data, settings and theme stay."""
    return apply_update_zip(download_update(repo, branch, timeout, token), root=root)


def cmd_update(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Install the newest version from GitHub (settings, theme and data untouched)."""
    local = app_version()
    say_title("update", f"installed {local}")
    try:
        token = str(load_config().get("github_token") or "")
    except Exception:  # noqa: BLE001 - a missing config only means: no token
        token = ""
    try:
        remote = fetch_latest_version(token=token)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        print(f"  {err('✗')} could not check GitHub: {exc}")
        if not token and getattr(exc, "code", None) == 404:
            print(f"  {muted('if the repo is still private, add your token as github_token in config.json')}")
        print(f"  {muted('check the connection and try again')}")
        return 1
    if not is_newer_version(remote, local):
        note = f" (GitHub has {remote})" if remote and remote != local else ""
        print(f"  {ok('✓')} already the newest version {value(local)}{muted(note)}")
        return 0
    print(f"  {accent('→')} newer version available: {value(remote)}  {muted('(you have ' + local + ')')}")
    if getattr(args, "check", False):
        print(f"  {muted('run: py -3 curator.py update   to install it')}")
        return 0
    try:
        changed = apply_update(token=token)
    except PlanError as exc:
        print(f"  {err('✗')} {exc}")
        return 1
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        print(f"  {err('✗')} download failed: {exc}")
        return 1
    print(f"  {ok('✓')} updated to {value(remote)}  {muted(str(len(changed)) + ' files')}")
    print(f"  {muted('config, login token, theme, snapshots and backups were left alone')}")
    print(f"  {muted('restart Curator to use the new version')}")
    return 0


def cmd_doctor(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Check everything the curator needs, and name the fix for anything missing."""
    import ctypes          # only the mic probe needs it; keeps module import light

    say_title("doctor", "setup check")
    problems = 0

    def check(label: str, good: bool, fix: str = "") -> None:
        nonlocal problems
        mark = ok("✓") if good else err("✗")
        print(f"  {mark} {label}" + ("" if good else f"  {muted(fix)}"))
        problems += 0 if good else 1

    version = sys.getwindowsversion()
    check(f"windows {version.major}.{version.minor} build {version.build}",
          version.major >= 10, "Windows 10 or newer is required")
    check(f"python {sys.version.split()[0]}", sys.version_info >= (3, 10), "need 3.10+")
    for module, fix in (("faster_whisper", "py -3 -m pip install --no-deps faster-whisper==1.2.1"),
                        ("PIL", "py -3 -m pip install pillow")):
        try:
            __import__(module)
            good = True
        except ImportError:
            good = False
        check(f"import {module}", good, fix)
    check("listener listen_py.py", LISTENER_PY.exists(), "restore it from a backup")
    try:
        config = load_config()
        check("config.json", True)
    except Exception as exc:  # noqa: BLE001
        config = {}
        check("config.json", False, str(exc)[:60])
    device = int(config.get("mic_device", 0))
    try:
        devices = int(ctypes.windll.winmm.waveInGetNumDevs())
        check(f"microphones ({devices} found, using {device})", devices > device, "set mic_device")
    except Exception as exc:  # noqa: BLE001
        check("microphone probe", False, f"{type(exc).__name__}: {exc}"[:60])
    model = str((config.get("local_stt") or {}).get("model") or "tiny.en")
    cache = Path(os.environ.get("USERPROFILE", "")) / ".cache" / "huggingface" / "hub"
    check(f"whisper model {model}", any(cache.glob(f"models--*faster-whisper-{model}*")),
          "it downloads on first use")
    if session is None:
        try:
            session = Session(config)
        except Exception:  # noqa: BLE001
            session = None
    try:
        session.request("GET", "/me") if session else None
        check("spotify login", session is not None, "run: py -3 curator.py login")
    except Exception as exc:  # noqa: BLE001
        check("spotify login", False, str(exc)[:60])
    try:
        player = (session.request("GET", "/me/player") or {}) if session else {}
        device = (player.get("device") or {}).get("name") or "none"
        blocked = [name for name, value in
                   ((player.get("actions") or {}).get("disallows") or {}).items() if value]
        mark = ok("\u00b7")
        note = f"  {muted('refuses now: ' + ', '.join(blocked))}" if blocked else ""
        print(f"  {mark} player: {device}" + note)
    except Exception:  # noqa: BLE001 - diagnostics only
        pass
    check("library snapshot", (HERE / "snapshots" / "collection.json").exists(),
          "run: py -3 curator.py collect")
    print()
    print(f"  {value(str(problems) + ' problem(s)')}" if problems else f"  {ok('all good')}")
    print()
    return 0 if not problems else 1


def cmd_voice(args: argparse.Namespace, session: Session) -> int:
    """Setup check and keyboard mode. Live listening lives in cmd_voice_manual."""
    if getattr(args, "check", False):
        say_title("voice", "setup check")
        print(f"  {ok('✓')} listener  {muted(LISTENER_PY.name)}")
        print(f"  {ok('✓')} python    {muted(sys.executable)}")
        print()
        return 0

    print(f"  {muted('type a phrase — blank line quits')}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            break
        action = _match_phrase(line)
        if not action:
            print(f"  {muted(line)}  {muted('·')}  {muted('no match')}")
        elif action == "close":
            return 0
        elif action == "player":
            cmd_player(args, session)
        elif action.startswith("play:"):
            print(f"  {_play_named(session, action[5:])}")
        elif action.startswith("song:"):
            print(f"  {_play_song(session, action[5:])}")
        elif action.startswith("queue:"):
            print(f"  {_queue_song(session, action[6:])}")
        else:
            print(f"  {_do(action, session)}")
    return 0


_WHISPER = {"model": None, "name": None, "warmed": None}
_WHISPER_LOCK = threading.Lock()   # preload and the first clip share one load

# Whisper renders "queue" as "Q", "Q-" or "cue" when it has no context, which
# broke "queue artist [ARTIST]" and "queue playlist [PLAYLIST]" outright.
# Priming it with the command vocabulary fixes those with no added latency
# (measured: 3/3 queue phrases recovered, 0.30 s vs 0.31 s per clip, and no
# hallucinated commands on 6 s of pure silence or room noise).
STT_PROMPT = (
    "play, pause, resume, next, back, skip, queue, queue song, queue playlist, "
    "queue artist, play song, play album, play artist, play liked songs, volume, "
    "louder, quieter, mute, unmute, repeat, shuffle, like this, unlike this, "
    "what is playing, system command, hey spotify, stop, stop listening"
)


def _load_whisper_locked(name: str):
    """Load the model while the caller already holds `_WHISPER_LOCK`."""
    if _WHISPER["model"] is None or _WHISPER["name"] != name:
        from faster_whisper import WhisperModel  # noqa: PLC0415

        print(f"  {muted(f'loading whisper-{name}…')}")
        # 8 threads was the sweet spot on a 16-core CPU (374 ms vs 455 ms
        # with the default); more threads than that made a short clip slower.
        threads = min(8, max(1, os.cpu_count() or 4))
        _WHISPER["model"] = WhisperModel(name, device="cpu", compute_type="int8",
                                         cpu_threads=threads)
        _WHISPER["name"] = name
        _WHISPER["warmed"] = None      # new model: first inference is cold again
    return _WHISPER["model"]


def _load_whisper(name: str):
    """The faster-whisper model for `name`, loaded at most once even from many threads.

    preload_local_stt() starts the load in the background at launch; a clip that
    arrives while that load is still running waits here on the same lock instead
    of loading a second copy of the model.
    """
    with _WHISPER_LOCK:
        return _load_whisper_locked(name)


def _warm_local_stt(name: str) -> None:
    """Load the model and run one tiny silent inference under the model lock.

    Loading alone leaves the first real decode paying buffer/kernel warm-up. A
    half-second silent pass runs at launch in the background (ignored output),
    so the first spoken clip is as fast as every later one. If anything goes
    wrong the preload stays best-effort - the first clip simply loads it itself.
    """
    with _WHISPER_LOCK:
        model = _load_whisper_locked(name)
        if _WHISPER.get("warmed") == name:
            return
        try:
            import numpy as np  # noqa: PLC0415

            silence = np.zeros(8000, dtype=np.float32)      # 0.5 s at 16 kHz
            segments, _info = model.transcribe(
                silence, language="en", beam_size=1, vad_filter=False,
                without_timestamps=True, condition_on_previous_text=False)
            for _segment in segments:
                pass
        except Exception:  # noqa: BLE001 - warm-up is best-effort
            return
        _WHISPER["warmed"] = name


def preload_local_stt(config: dict) -> None:
    """Load and warm the model in the background so the first command isn't slow."""
    cfg = config.get("local_stt") or {}
    if not cfg.get("enabled"):
        return
    name = str(cfg.get("model") or RECOMMENDED_MODEL)

    def load() -> None:
        try:
            _warm_local_stt(name)
        except Exception as exc:  # noqa: BLE001 - best effort; a real clip reports the error
            print(f"  local stt preload failed: {type(exc).__name__}: {str(exc)[:120]}")

    threading.Thread(target=load, daemon=True).start()


def hotword_titles(limit: int = 6) -> str:
    """The user's own most-played titles, to bias the recognizer towards them.

    Whisper mishears unfamiliar titles when the audio is even slightly noisy
    ("[SONG]" came back as "[MISHEARD SONG]", and under heavier noise as "play [MISHEARD SONG]"). Priming it with the songs this listener actually plays fixes that
    at the source - measured on a noisy clip: base prompt "play [MISHEARD SONG]", with
    the title in the prompt "play, [SONG]".
    """
    tracks = _collection_tracks()
    if not tracks:
        return ""
    ranked = sorted(_COLLECTION["rank"].items(), key=lambda pair: pair[1])[:limit]
    titles: list[str] = []
    seen: set[str] = set()
    for uri, _position in ranked:
        title = str((tracks.get(uri) or {}).get("title") or "").strip()
        key = title.casefold()
        if title and key not in seen:
            seen.add(key)
            titles.append(title)
    return ", ".join(titles)


#: Words that may come before "spotify" and still be the catchphrase.
_WAKE_FILLERS = ("hey", "hay", "hi", "he", "a", "ay", "uh", "oh", "ok", "okay",
                 "yeah", "yo", "um", "so", "and")


def _sound_key(text: str) -> str:
    """A crude sound-alike key: "spot if I", "spodify" and "Spotify" all give "sptf".

    Lowercase letters only; "ph" reads as "f", d and t are the same sound (the
    American flap in "spodify"), doubled letters collapse and every vowel except
    a leading one is dropped. Used only to recognise the built-in wake words
    ("hey spotify" / "system command") while they are configured, never for
    song titles or custom phrases.
    """
    letters = re.sub(r"[^a-z]", "", str(text).lower()).replace("ph", "f").replace("d", "t")
    letters = re.sub(r"(.)\1+", r"\1", letters)
    return letters[:1] + re.sub(r"[aeiouy]", "", letters[1:])


#: Sound keys of the filler words (see _sound_key), derived so they cannot drift.
_FILLER_KEYS = {_sound_key(word) for word in _WAKE_FILLERS}

#: Sound keys of the two built-in phrases. The fuzzy scans in split_wake only run
#: while the matching built-in phrase is still one of the configured phrases.
_SYSTEM_SOUND = _sound_key("system command")
_SPOTIFY_SOUND = _sound_key("hey spotify")


def normalize_wake_phrase(text) -> str:
    """One activation phrase, cleaned: lower-case, single spaces, trimmed.

    Empty when it cannot wake anything (fewer than two letters or digits: "",
    " ", "a", "??").
    """
    phrase = " ".join(str(text or "").lower().replace(",", " ").split())
    phrase = phrase.strip(" .-!?:;'\"")
    if sum(char.isalnum() for char in phrase) < 2:
        return ""
    return phrase[:40]


def _wake_phrase_regex(phrases) -> "re.Pattern":
    """One pattern matching any of `phrases` the way a transcript writes them.

    Case-blind; a comma or space between the words ("Hey, Spotify!"), a plural
    last word ("system commands") and run-together words ("heyspotify") all
    match. Longest phrase first, so "hey spotify" wins over a shorter "hey".
    """
    alternatives = []
    for phrase in sorted(phrases, key=lambda item: len(str(item)), reverse=True):
        words = [re.escape(word) for word in re.findall(r"[^\W_]+", str(phrase).lower())]
        if not words:
            continue
        words[-1] += "s?"                 # escaped first, so the ? stays a quantifier
        alternatives.append(r"[\s,]*".join(words))
    if not alternatives:
        return re.compile(r"(?!x)x")          # matches nothing
    return re.compile(r"\b(?:" + "|".join(alternatives) + r")\b", re.IGNORECASE)


#: Activation phrases in force; (re)set by set_wake_phrases (load_config and
#: Settings -> Activation Phrases). The built-in pair applies until one does.
_WAKE_PHRASES: tuple = tuple(DEFAULT_WAKE_PHRASES)
#: Shared with the GUI: any configured activation phrase, as a transcript writes it.
WAKE_RE = _wake_phrase_regex(_WAKE_PHRASES)
#: Fuzzy sound-alike scans for the built-ins, on while that phrase is configured.
_FUZZY_SYSTEM = True
_FUZZY_SPOTIFY = True


def wake_phrases() -> list:
    """The activation phrases in force right now, in the order they were saved."""
    return list(_WAKE_PHRASES)


def set_wake_phrases(phrases) -> list:
    """Install the activation phrases (up to MAX_WAKE_PHRASES) and return them.

    Each is cleaned by normalize_wake_phrase, de-duplicated case-blind, and
    anything past the third is dropped. A list with nothing usable brings the
    defaults back, so the mic can never be left with no way to wake it.
    """
    global WAKE_RE, _WAKE_PHRASES, _FUZZY_SYSTEM, _FUZZY_SPOTIFY
    if isinstance(phrases, str):
        phrases = [phrases]
    cleaned: list = []
    for item in phrases or ():
        phrase = normalize_wake_phrase(item)
        if phrase and phrase not in cleaned:
            cleaned.append(phrase)
    cleaned = cleaned[:MAX_WAKE_PHRASES] or list(DEFAULT_WAKE_PHRASES)
    _WAKE_PHRASES = tuple(cleaned)
    WAKE_RE = _wake_phrase_regex(_WAKE_PHRASES)
    keys = [_sound_key(phrase) for phrase in _WAKE_PHRASES]
    _FUZZY_SYSTEM = any(key.startswith(_SYSTEM_SOUND) for key in keys)
    _FUZZY_SPOTIFY = any(key.endswith("sptf") for key in keys)
    return cleaned


def stt_prompt() -> str:
    """STT_PROMPT plus any custom activation phrases, for Whisper's initial prompt.

    The built-in pair is already in STT_PROMPT. Priming Whisper with a user's own
    phrase is what lets it recognise "hey jarvis" at all.
    """
    base = _norm(STT_PROMPT)
    extra = [phrase for phrase in _WAKE_PHRASES if _norm(phrase) not in base]
    return STT_PROMPT + (", " + ", ".join(extra) if extra else "")


#: What may follow "spot" in a real mis-hearing of "spotify": the "i-f" tail.
#: "spot of" leaves "of", "spotted" leaves "et", "spiteful" has no spot start.
_SPOTIFY_TAIL_RE = re.compile(r"[ia]?f[iy]?")


def _wake_letters(text: str) -> str:
    """Lower-case a-z only, ph read as f, d read as t, doubled letters collapsed."""
    letters = re.sub(r"[^a-z]", "", str(text).lower()).replace("ph", "f").replace("d", "t")
    return re.sub(r"(.)\1+", r"\1", letters)


def _looks_like_spotify(letters: str) -> bool:
    """True when `letters` has the "spot-i-f" shape of the word spotify.

    Covers the real recognizer spellings: spotify, spotifi, spotiphy, "spot if I"
    (spotifi), "spot a fi" (spotafi), spodify (d read as t -> spotify). The old
    s-p-t-f consonant-skeleton test also accepted ordinary phrases and woke the
    mic on them: "a spot of tea" (spotof), "spit of rain", "spotted", "spite".
    Those leave something other than the short i-f tail after "spot".
    """
    if not letters.startswith("spot"):
        return False
    tail = letters[4:]
    return bool(tail) and _SPOTIFY_TAIL_RE.fullmatch(tail) is not None


def _wake_is_spotify(joined: str) -> bool:
    """True when the letters sound like "spotify" (optionally after a filler)."""
    letters = _wake_letters(joined)
    if _looks_like_spotify(letters):
        return True
    for filler in _WAKE_FILLERS:
        if letters.startswith(filler) and len(letters) > len(filler):
            if _looks_like_spotify(letters[len(filler):]):
                return True
    return False


def split_wake(text: str) -> Optional[tuple]:
    """Split an utterance around a wake phrase: (before, request), or None.

    "hey spotify play [SONG]" -> ("", "play [SONG]"); "system command" ->
    ("", ""); "play spotify playlist" -> None (a bare "spotify" only counts at
    the start of what was said). The configured activation phrases (default
    "system command", "hey spotify"; Settings -> Activation Phrases) go through
    WAKE_RE. For the built-in two, while still configured, a sound-alike scan
    then catches what speech recognition actually writes down for them: "hey
    spotifi", "hey spot if I", "a spotify", "spodify", "heyspotify", "hey
    spot" and a clipped first syllable ("spotify ...", "spotify play [SONG]"),
    plus "systems command" / "system comand". Custom phrases match as heard
    (case, punctuation, spacing and a plural last word aside).
    """
    low = " ".join(str(text).lower().split())
    match = WAKE_RE.search(low)
    if match:
        before = low[:match.start()].strip(" ,.-!?:")
        after = low[match.end():].strip(" ,.-!?:")
        return before, after
    tokens = list(re.finditer(r"[a-z0-9']+", low))
    if not tokens:
        return None

    def split_at(first: int, last: int) -> tuple:
        before = low[:tokens[first].start()].strip(" ,.-!?:")
        after = low[tokens[last].end():].strip(" ,.-!?:")
        return before, after

    # "system command(s)": tolerance for systems / sistem / comand / one word.
    # Only while "system command" is still a configured phrase - a custom set
    # that dropped it must not wake on it.
    if _FUZZY_SYSTEM:
        for index, token in enumerate(tokens):
            key = _sound_key(token.group(0))
            if key.startswith("sstmcmnt"):
                return split_at(index, index)
            if key in ("sstm", "sstms") and index + 1 < len(tokens):
                nxt = _sound_key(tokens[index + 1].group(0))
                if nxt in ("cmnt", "cmnts"):
                    return split_at(index, index + 1)

    # "hey spotify" and its sound-alikes: only at the start of the utterance,
    # so ordinary speech that merely mentions Spotify never activates the mic;
    # only while "hey spotify" is still a configured phrase.
    for start in range(len(tokens) if _FUZZY_SPOTIFY else 0):
        if start and _sound_key(tokens[start].group(0)) not in _FILLER_KEYS:
            break
        joined = ""
        for end in range(start, min(start + 4, len(tokens))):
            joined += tokens[end].group(0)
            if len(joined) > 16:
                break
            hit = _wake_is_spotify(joined)
            if not hit and end == start + 1:
                # "hey spot": a clipped "spotify" right after a real hey-word.
                # The second word must be a "spot..." form: a bare s-p-t
                # skeleton also caught "hey speed", "hey spit", "he sped",
                # "hi speed" and "hey spout", then ran the rest as a command.
                first = tokens[start].group(0).lower()
                second = tokens[end].group(0).lower()
                hit = (re.fullmatch(r"h[ae]y+", first) is not None
                       and _wake_letters(second) in ("spot", "spots", "spoti", "spoty"))
            if hit:
                # "spot if i" hits on "spot if"; take the dangling "i" too
                while end + 1 < len(tokens) and len(joined) < 16:
                    wider = joined + tokens[end + 1].group(0)
                    if not _wake_is_spotify(wider):
                        break
                    joined, end = wider, end + 1
                return split_at(start, end)
    return None


def _prompt_echo(text: str, prompt: str = STT_PROMPT) -> bool:
    """True when a transcript is really the prompt being read back.

    Whisper echoes its `initial_prompt` when the clip is mostly noise - at heavy
    noise the plain command prompt produced "play, resume, play, resume,", which
    the matcher would happily act on. Only a four-token-plus line made entirely
    of the fixed command vocabulary counts as an echo.

    Two things must never be mistaken for an echo:
      * anything containing a wake phrase ("system command ..." or "hey
        spotify ...") - that is a deliberate request, and dropping it is why
        "system command play [SONG]" used to vanish whenever "[SONG]" was in
        the hotwords;
      * hotword song titles - those are content, not prompt noise, so the check
        uses STT_PROMPT's vocabulary rather than the augmented prompt.
    """
    if WAKE_RE.search(str(text)):
        return False
    words = _norm(text).split()
    if len(words) < 4:
        return False
    allowed = set(_norm(STT_PROMPT).split())
    return all(word in allowed for word in words)


def _clip_samples(wav: Path):
    """16 kHz mono 16-bit PCM WAV -> float32 samples, or None for any other format.

    faster-whisper decodes a file path through PyAV, which costs ~34 ms for a
    2.8 s clip. The listener already writes exactly 16 kHz mono 16-bit PCM, so
    reading those bytes directly hands the model the identical samples
    (measured: diff 0.0 vs decode_audio) and skips the decode.
    """
    try:
        import wave  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
        with wave.open(str(wav), "rb") as handle:
            if (handle.getnchannels(), handle.getsampwidth(), handle.getframerate(),
                    handle.getcomptype()) != (1, 2, 16000, "NONE"):
                return None
            raw = handle.readframes(handle.getnframes())
    except Exception:  # noqa: BLE001 - anything unusual goes through the path decode
        return None
    if not raw:
        return None
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _local_transcribe(wav: Path, config: dict,
                      extra_prompt: str = "") -> Optional[str]:
    """Offline transcription with faster-whisper. Free, no account, no upload."""
    cfg = config.get("local_stt") or {}
    if not cfg.get("enabled"):
        return None
    name = str(cfg.get("model") or RECOMMENDED_MODEL)
    try:
        model = _load_whisper(name)
    except ImportError:
        print(f"  {warn('local stt')}  {muted('faster-whisper is not installed')}")
        return None
    except Exception as exc:  # noqa: BLE001 - download or load failure
        print(f"  {warn('local stt')}  {muted(str(exc)[:120])}")
        return None
    prompt = stt_prompt() + (", " + extra_prompt.strip()[:160] if extra_prompt else "")
    samples = _clip_samples(Path(wav))       # skip the PyAV decode for our own clips
    try:
        segments, _info = model.transcribe(
            samples if samples is not None else str(wav),
            language="en",
            beam_size=1,
            vad_filter=False,
            without_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        if text and _prompt_echo(text, prompt):
            return None                    # noise read back as the prompt
    except Exception as exc:  # noqa: BLE001
        print(f"  {warn('local stt')}  {muted(str(exc)[:120])}")
        return None
    return text or None


def _cloud_transcribe(wav: Path, config: dict,
                      extra_prompt: str = "") -> Optional[str]:
    """One POST to the transcription endpoint. Returns text, or None if unavailable."""
    cfg = config.get("cloud_stt") or {}
    key = str(cfg.get("api_key") or "").strip()
    if not key:
        return None
    model = str(cfg.get("model") or "whisper-1")
    prompt = stt_prompt() + (", " + extra_prompt.strip()[:160] if extra_prompt else "")
    try:
        audio = wav.read_bytes()
    except OSError:
        return None
    if not audio:
        return None

    boundary = "----curator" + secrets.token_hex(8)
    body = b"".join(
        [
            f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{model}\r\n'.encode(),
            f'--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'.encode(),
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="prompt"'
                f'\r\n\r\n{prompt}\r\n'
            ).encode(),
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{wav.name}"\r\nContent-Type: audio/wav\r\n\r\n'
            ).encode(),
            audio,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    request = urllib.request.Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        text = str(payload.get("text") or "").strip()
        return text or None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:120]
        print(f"  {warn('cloud stt')}  {muted(f'{exc.code}: {detail}')}")
        return None
    except urllib.error.URLError as exc:
        print(f"  {warn('cloud stt')}  {muted(str(exc.reason))}")
        return None


def cmd_mic(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Speak for a few seconds and see whether SAPI receives any audio at all."""
    if not MIC_CHECK_PS1.exists():
        raise PlanError(f"missing {MIC_CHECK_PS1.name}")
    powershell = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"),
        "System32", "WindowsPowerShell", "v1.0", "powershell.exe",
    )
    seconds = str(getattr(args, "seconds", 6))
    say_title("microphone", f"{seconds}s test")
    print(f"  {muted('speak normally now…')}")
    print()
    try:
        out = subprocess.run(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(MIC_CHECK_PS1), "-Seconds", seconds],
            capture_output=True, text=True, timeout=int(seconds) + 30, encoding="utf-8", errors="replace",
        ).stdout
    except subprocess.TimeoutExpired:
        raise PlanError("the microphone test did not finish") from None

    vals = dict(
        line.split("=", 1) for line in out.splitlines() if "=" in line and not line.startswith(" ")
    )
    heard = vals.get("HEARD", "").strip()
    matches = int(float(vals.get("MATCHES", "0") or 0))
    device = vals.get("DEVICE", "unknown").strip()
    device_comm = vals.get("DEVICE_COMM", "").strip()

    print(f"  {muted('sapi input    ')}  {value(device)}")
    if device_comm and device_comm != device:
        print(f"  {muted('comms input   ')}  {muted(device_comm)}")
    m = f"{matches} match" if matches == 1 else f"{matches} matches"
    print(f"  {muted('recognised    ')}  {value(m)}")
    if heard:
        print(f"  {muted('heard         ')}  {value(heard)}")
    print()
    if matches == 0:
        print(f"  {err('no speech recognised')}")
        print(f"  {muted('say: microphone test')}  {muted('— clearly, while this runs')}")
        return 1
    print(f"  {ok('microphone and recogniser are working')}")
    return 0


def cmd_window(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    if os.name != "nt":
        raise PlanError("window placement is Windows only")
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                    ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint), ("flags", ctypes.c_uint),
                    ("showCmd", ctypes.c_uint), ("ptMin", ctypes.c_long * 2),
                    ("ptMax", ctypes.c_long * 2), ("rcNormal", RECT)]

    # --- monitors ---
    monitors = []
    MonitorEnumProc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)

    def _mon(hmon, hdc, lprc, data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            monitors.append((hmon, info, bool(info.dwFlags & 1)))
        return 1

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(_mon), 0)
    if not monitors:
        raise PlanError("no monitors reported by Windows")
    secondary = [m for m in monitors if not m[2]]
    target = secondary[0] if secondary else monitors[0]
    _, info, _ = target
    work = info.rcWork

    # --- find Spotify's main window ---
    wins = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)

    def _win(hwnd, data):
        if not user32.IsWindowVisible(hwnd):
            return 1
        # Match by owning process, not title: other Chromium apps (Bionic, Discord)
        # also use the same window class, and their titles can contain "spotify".
        # Official Spotify is Chromium (Chrome_WidgetWin_1); Spotifast is not, so
        # its process alone decides which window is the player.
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = k32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return 1
        try:
            path = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if not k32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                return 1
            exe = path.value.lower()
            if exe.endswith("spotify.exe"):
                cls = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls, 256)
                if cls.value != "Chrome_WidgetWin_1":
                    return 1
            elif not exe.endswith("spotifast.exe"):
                return 1          # not a Spotify client window
        finally:
            k32.CloseHandle(handle)
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        area = (r.right - r.left) * (r.bottom - r.top)
        wins.append((area, hwnd))
        return 1

    deadline = time.time() + 4.0      # give a just-launched window a moment
    while time.time() < deadline:
        wins = []
        user32.EnumWindows(EnumProc(_win), 0)
        if wins:
            break
        time.sleep(0.25)
    if not wins:
        raise PlanError("no Spotify window found")
    hwnd = max(wins)[1]

    # --- already correct? leave it completely untouched ---
    current = WINDOWPLACEMENT()
    current.length = ctypes.sizeof(WINDOWPLACEMENT)
    user32.GetWindowPlacement(hwnd, ctypes.byref(current))
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    tol = 30
    already = (
        current.showCmd == 3
        and abs(rect.left - work.left) <= tol
        and abs(rect.top - work.top) <= tol
        and abs((rect.right - rect.left) - (work.right - work.left)) <= 2 * tol
    )
    if already:
        if not getattr(args, "quiet", False):
            print("  spotify already maximised on monitor 2 - untouched")
        return 0

    # --- restore, move to the target monitor, maximise ---
    user32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    time.sleep(0.15)
    user32.SetWindowPos(hwnd, 0, work.left, work.top,
                        work.right - work.left, work.bottom - work.top, 0x0040)
    time.sleep(0.15)
    user32.ShowWindow(hwnd, 3)                      # SW_MAXIMIZE
    time.sleep(0.4)

    place = WINDOWPLACEMENT()
    place.length = ctypes.sizeof(WINDOWPLACEMENT)
    user32.GetWindowPlacement(hwnd, ctypes.byref(place))
    size = f"{work.right - work.left}x{work.bottom - work.top}"
    label = "maximized" if place.showCmd == 3 else f"showCmd={place.showCmd}"
    if not getattr(args, "quiet", False):
        print(f"  spotify {label} on monitor 2: {size} at {work.left},{work.top}")
    return 0 if place.showCmd == 3 else 1


# --------------------------------------------------------------------------- #
# One-process launcher
# --------------------------------------------------------------------------- #


def _running(exe_names: set) -> set:
    """Which of these exe names are running? Toolhelp snapshot: ~5ms, no child process."""
    if os.name != "nt":
        return set()
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]

    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == 0xFFFFFFFFFFFFFFFF:
        return set()
    found: set = set()
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            name = entry.szExeFile.lower()
            if name in exe_names:
                found.add(name)
                if found == exe_names:
                    break
            more = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return found


def _wait_for(exe: str, names: set, seconds: float = 5.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if exe in _running(names):
            return True
        time.sleep(0.25)
    return exe in _running(names)


def cmd_launch(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    """Spotify -> (place window) -> Toastify -> voice, all in this one process."""
    try:                                  # title before the prompt so the window is identifiable
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW("Curator")
    except Exception:  # noqa: BLE001
        pass

    try:
        return _launch(args, session)
    except Exception as exc:  # noqa: BLE001 - never vanish without a trace
        import traceback

        log = HERE / "snapshots" / "launch.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(
                time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + traceback.format_exc(),
                encoding="utf-8",
            )
        except OSError:
            pass
        print()
        print(f"  {err('launch failed')}  {exc}")
        print(f"  {muted('traceback written to')} {log}")
        print(f"  {muted('press Enter to close')}")
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass
        return 1


PID_FILE = HERE / "snapshots" / "curator.pid"


def _close_previous_instance() -> Optional[int]:
    """Kill the curator started earlier (and, via its job object, its listener)."""
    if not PID_FILE.exists():
        return None
    try:
        previous = int(PID_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    if previous == os.getpid():
        return None

    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    probe = k32.OpenProcess(0x1000, False, previous)      # QUERY_LIMITED_INFORMATION
    if not probe:
        return None                                        # already gone
    try:
        path = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(1024)
        if not k32.QueryFullProcessImageNameW(probe, 0, path, ctypes.byref(size)):
            return None
        if not path.value.lower().endswith("python.exe"):
            return None                                    # PID got reused: leave it be
    finally:
        k32.CloseHandle(probe)

    killer = k32.OpenProcess(0x0001, False, previous)      # PROCESS_TERMINATE
    if not killer:
        return None
    try:
        k32.TerminateProcess(killer, 0)
    finally:
        k32.CloseHandle(killer)
    return previous


def _launch(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    mode = "voice"          # always opens with voice; no prompt any more

    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    closed = _close_previous_instance()
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    if closed:
        time.sleep(0.6)      # let the old window disappear first

    print()
    print(f"  {accent('●')}  {value('Curator v1')}")
    print(f"  {rule()}")
    print()
    print(f"  {err('Recording: Audio')}")
    print()

    names = {"toastify.exe", *CLIENT_EXES}

    # 1. Spotify - whichever client this PC has: a client that is already running,
    #    else Spotifast when it is installed, else the official client's link.
    running = _running(names)
    client = next((exe for exe in CLIENT_EXES if exe in running), "")
    if not client:
        client, client_path = _client_to_start()
        client_name = "Spotifast" if client == "spotifast.exe" else "Spotify"
        print(f"  {accent('→')} starting {client_name}")
        try:
            os.startfile(client_path or "spotify:")
        except OSError as exc:
            print(f"  {warn('!')} could not launch {client_name}: {exc}")
    spotify_up = _wait_for(client, names)
    print(f"  {muted('[1]')} Spotify   {ok('running') if spotify_up else warn('not detected')}")

    # 2. maximise on the second display
    if spotify_up:
        try:
            cmd_window(argparse.Namespace(quiet=True), None)
            print(f"  {muted('[2]')} Maximized Spotify on Monitor 2")
        except (SpotifyError, PlanError) as exc:
            print(f"  {muted('[2]')} {warn(str(exc))}")

    # 3. Toastify
    toastify = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Toastify", "Toastify.exe")
    if "toastify.exe" not in _running(names) and os.path.exists(toastify):
        print(f"  {accent('→')} starting Toastify")
        try:
            os.startfile(toastify)
        except OSError as exc:
            print(f"  {warn('!')} could not launch Toastify: {exc}")
    toast_up = _wait_for("toastify.exe", names)
    print(f"  {muted('[3]')} Toastify  {ok('running') if toast_up else warn('not detected')}")

    # 4. voice
    if mode == "voice":
        if spotify_up:                      # Spotify can re-apply its window state
            try:
                cmd_window(argparse.Namespace(quiet=True), None)
            except (SpotifyError, PlanError):
                pass
        print(f"  {muted('[4]')} Curator   {ok('running')}")
        print()
        voice_args = argparse.Namespace(typed=False, check=False)
        return cmd_voice_manual(voice_args, session or Session(load_config()))

    print(f"  {muted('[4]')} {muted('skipped')}")
    time.sleep(0.8)
    return 0


# --------------------------------------------------------------------------- #
# Query your own collection
# --------------------------------------------------------------------------- #


def cmd_query(args: argparse.Namespace, session: Optional[Session] = None) -> int:
    term = " ".join(str(args.term).lower().split())
    if not term:
        raise PlanError("give me something to search for")

    rows: list[dict] = []
    source = Path(args.source)
    if source.exists():
        data = json.loads(source.read_text(encoding="utf-8"))
        tracks = data.get("tracks") or {}
        liked = data.get("liked") or {}
        rank = {u: i for i, u in enumerate(data.get("top_tracks") or [], 1)}
        hits: dict[str, int] = {}
        for pl in data.get("playlists") or []:
            for uri in set(pl.get("uris") or []):
                hits[uri] = hits.get(uri, 0) + 1
        for uri, rec in tracks.items():
            hay = f"{rec.get('title', '')} {' '.join(rec.get('artists') or [])} {rec.get('album', '')}".lower()
            if term in hay:
                rows.append(
                    {
                        "title": rec.get("title") or "?",
                        "artists": ", ".join(rec.get("artists") or []),
                        "year": rec.get("release_year") or "",
                        "liked": uri in liked,
                        "lists": hits.get(uri, 0),
                        "rank": rank.get(uri),
                        "uri": uri,
                    }
                )
        rows.sort(key=lambda r: (-int(r["liked"]), -r["lists"], r["rank"] or 10 ** 9, r["title"].lower()))

    say_title("query", f'"{args.term}"')
    if not rows:
        print(f"  {warn('!')} nothing in your collection matches")
        if not source.exists():
            print(f"  {muted('no collection snapshot — run: collect')}")
    else:
        print(f"  {value(str(len(rows)))} {muted('in your collection')}")
        print()
        for row in rows[: args.limit]:
            flags = []
            if row["liked"]:
                flags.append(ok("liked"))
            if row["lists"]:
                n = row["lists"]
                flags.append(muted(f"{n} list" if n == 1 else f"{n} lists"))
            if row["rank"]:
                flags.append(muted(f"replay #{row['rank']}"))
            tail = f"   {muted('·')}   " + f"   {muted('·')}   ".join(flags) if flags else ""
            year = f" {muted('(' + str(row['year']) + ')')}" if row["year"] else ""
            print(f"  {value(row['title'])}{year}  {muted('·')}  {muted(row['artists'])}{tail}")
        if len(rows) > args.limit:
            print(f"\n  {muted(f'… {len(rows) - args.limit} more (use --limit)')}")

    if args.online and session is not None:
        print()
        print(f"  {muted('spotify catalog')}")
        print(f"  {rule()}")
        try:
            page = session.request("GET", "/search", params={"q": args.term, "type": "track", "limit": 5})
            for item in (page.get("tracks") or {}).get("items") or []:
                track = track_from_api(item)
                print(f"  {value(track.title)}  {muted('·')}  {muted(track.artists)}")
        except SpotifyError as exc:
            print(f"  {warn('!')} {exc}")
    print()
    return 0


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #


def save_backup(playlist_id: str, meta: dict, tracks: list[Track]) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # Always suffix a counter so two writes in the same second can't collide,
    # and so filenames still sort chronologically.
    counter = 0
    while True:
        counter += 1
        path = BACKUP_DIR / f"{playlist_id}-{stamp}-{counter:02d}.json"
        if not path.exists():
            break
    path.write_text(
        json.dumps(
            {
                "playlist_id": playlist_id,
                "name": meta.get("name"),
                "description": meta.get("description"),
                "public": meta.get("public"),
                "uris": [t.uri for t in tracks if t.addable],
                "tracks": [
                    {"index": t.index, "label": t.label, "uri": t.uri} for t in tracks
                ],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def _wait_for_items(
    session: Session, playlist_id: str, expected: list[str], attempts: int = 6
) -> tuple[list[str], list[Track]]:
    """Read back a playlist, tolerating Spotify's read-after-write lag."""
    got: list[str] = []
    tracks: list[Track] = []
    for attempt in range(attempts):
        _, tracks = fetch_playlist(session, playlist_id)
        got = [t.uri for t in tracks if t.addable]
        if got == expected:
            return got, tracks
        if attempt < attempts - 1:
            time.sleep(1.0)
    return got, tracks


def replace_items(session: Session, playlist_id: str, uris: list[str]) -> None:
    """Make the playlist contain exactly `uris`, in order."""
    head, tail = uris[:MAX_ITEMS_PER_WRITE], uris[MAX_ITEMS_PER_WRITE:]
    session.request("PUT", f"/playlists/{playlist_id}/items", body={"uris": head})
    for start in range(0, len(tail), MAX_ITEMS_PER_WRITE):
        session.request(
            "POST",
            f"/playlists/{playlist_id}/items",
            body={"uris": tail[start : start + MAX_ITEMS_PER_WRITE]},
        )


def apply_settings(session: Session, playlist_id: str, settings: dict, meta: dict) -> None:
    body: dict = {}
    for key in ("name", "description", "public"):
        if key in settings and settings[key] != meta.get(key):
            body[key] = settings[key]
    if not body:
        return
    session.request("PUT", f"/playlists/{playlist_id}", body=body)
    # Spotify accepts `public` and silently ignores it, so verify instead of trusting the 200.
    after = session.request("GET", f"/playlists/{playlist_id}")
    applied = [k for k in body if after.get(k) == body[k]]
    ignored = [k for k in body if k not in applied]
    if applied:
        print(f"  updated details: {', '.join(applied)}")
    for key in ignored:
        print(
            f"  note: {key} did not change — Spotify ignores it via the API. "
            "Visibility can only be changed in the Spotify app.",
            file=sys.stderr,
        )


def cmd_apply(args: argparse.Namespace, session: Session) -> int:
    plan = load_plan(args)
    playlist_id, meta, before, after, log = _build_plan(session, plan, args.playlist)
    _report(meta, before, after, log, plan, show_order=not args.summary)

    owner = (meta.get("owner") or {}).get("id")
    me = session.request("GET", "/me").get("id")
    if owner and me and owner != me and not meta.get("collaborative"):
        raise PlanError(
            f"You don't own this playlist (owner: {owner}) and it isn't collaborative, "
            "so Spotify will refuse the write."
        )

    unaddable = [t for t in before if not t.addable]
    kept_unaddable = [t for t in after if not t.addable]
    if unaddable and len(kept_unaddable) < len(unaddable) and not args.drop_local:
        sample = "\n".join(f"  #{t.index} {t.label}" for t in unaddable[:5])
        raise PlanError(
            "This playlist contains local files or unavailable items that can't be written "
            f"back through the API:\n{sample}\n"
            "Applying the plan would drop them. Re-run with --drop-local if that's fine."
        )

    uris = [t.uri for t in after if t.addable]
    if not args.yes and not _confirm("Apply these changes to the playlist?"):
        print("\nNothing was written. Re-run with --yes to commit.")
        return 0

    if not log and not plan.get("settings"):
        print("\nNothing to change. No write performed.")
        return 0

    backup = save_backup(playlist_id, meta, before)
    print(f"\nBackup written: {backup.relative_to(HERE) if backup.is_relative_to(HERE) else backup}")

    settings = plan.get("settings") or {}
    if settings:
        apply_settings(session, playlist_id, settings, meta)

    if log:
        print(f"  writing {len(uris)} items…")
        replace_items(session, playlist_id, uris)

    got, verified = _wait_for_items(session, playlist_id, uris)
    if got == uris:
        print(f"  verified: {len(got)} items in the expected order")
    else:
        print("  WARNING: playlist state does not match the plan.", file=sys.stderr)
        print(f"    expected {len(uris)} items, found {len(got)}", file=sys.stderr)
        print(f"    revert with:  undo {playlist_id} --yes", file=sys.stderr)
        return 1

    print(f"\nDone: {len(verified)} tracks · {total_minutes(verified)}")
    return 0


def cmd_undo(args: argparse.Namespace, session: Session) -> int:
    playlist_id = resolve_playlist(session, args.playlist)
    backups = sorted(BACKUP_DIR.glob(f"{playlist_id}-*.json"))
    if not backups:
        raise PlanError(f"No backups found for playlist {playlist_id}")
    print("Available backups (oldest first):")
    for backup in backups:
        print(f"  {backup.name}")
    chosen = backups[-1]
    data = json.loads(chosen.read_text(encoding="utf-8"))

    if not args.yes and not _confirm(
        f"Restore {len(data.get('uris', []))} items from {chosen.name}?"
    ):
        print("\nNothing was written. Re-run with --yes to restore.")
        return 0

    save_backup(playlist_id, data, [])
    replace_items(session, playlist_id, list(data.get("uris") or []))
    if args.settings and any(data.get(k) is not None for k in ("name", "description", "public")):
        body = {k: data[k] for k in ("name", "description", "public") if data.get(k) is not None}
        if body:
            session.request("PUT", f"/playlists/{playlist_id}", body=body)
    _, after = fetch_playlist(session, playlist_id)
    print(f"Restored {len(after)} tracks from {chosen.name}.")
    return 0


# --------------------------------------------------------------------------- #
# Self test (no credentials, no network)
# --------------------------------------------------------------------------- #


def _selftest() -> int:
    def make(title: str, artist: str, minutes: float, uri_id: str) -> Track:
        return Track(0, f"spotify:track:{uri_id}", uri_id, title, artist, "Album", int(minutes * 60000))

    def fake_search(query: str) -> Track:
        return make("[SONG 5]", "[ARTIST 5]", 7.8, "letit")

    def run(ops: list[dict], tracks: list[Track]) -> list[Track]:
        return apply_ops(tracks, ops, fake_search, [])

    base = [
        make("[SONG 1]", "[ARTIST 1]", 5.9, "a1"),
        make("[SONG 2]", "[ARTIST 1] & [ARTIST 2]", 4.0, "a2"),
        make("[SONG 3]", "[ARTIST 3]", 4.3, "a3"),
        make("[SONG 4]", "[ARTIST 4]", 4.1, "a4"),
        make("[SONG 3]", "[ARTIST 3]", 4.3, "a3"),  # duplicate
    ]

    # index removal (1-based)
    assert [t.title for t in run([{"op": "remove", "match": "#1"}], base)][0] == "[SONG 2]"
    # uri removal
    assert len(run([{"op": "remove", "match": "spotify:track:a2"}], base)) == 4
    # artist removal
    out = run([{"op": "remove_artist", "artist": "[ARTIST 1]"}], base)
    assert all("[ARTIST 1]" not in t.artists for t in out) and len(out) == 3
    # add at position, reindexed
    out = run([{"op": "add", "search": "[SONG 5]", "position": 1}], base)
    assert out[0].title == "[SONG 5]" and out[0].index == 1 and len(out) == 6
    # add appends at the end
    out = run([{"op": "add", "search": "[SONG 4]"}], base)
    assert len(out) == 6 and out[-1].title == "[SONG 5]"
    # move: last -> first
    out = run([{"op": "move", "match": "#5", "position": 1}], base)
    assert out[0].uri == "spotify:track:a3"
    # trim by items
    assert len(run([{"op": "trim", "max_items": 2}], base)) == 2
    # trim by minutes, dropping from the end
    out = run([{"op": "trim", "max_minutes": 10}], base)
    assert sum(t.duration_ms for t in out) <= 60000 * 10
    # dedupe
    assert len(run([{"op": "dedupe"}], base)) == 4
    # ops run in sequence; indexes refer to the state at that moment
    out = run([{"op": "remove", "match": "[SONG 1]"}, {"op": "remove", "match": "#1"}], base)
    assert [t.title for t in out[:2]] == ["[SONG 3]", "[SONG 4]"]
    # ambiguity is an error, not a guess
    try:
        run([{"op": "remove", "match": "[SONG 3]"}], base)
    except PlanError as exc:
        assert "ambiguous" in str(exc)
    else:
        raise AssertionError("ambiguous match should have been rejected")
    # "all": true resolves ambiguity
    assert len(run([{"op": "remove", "match": "[SONG 3]", "all": True}], base)) == 3
    # unknown op is rejected
    try:
        run([{"op": "shuffle"}], base)
    except PlanError:
        pass
    else:
        raise AssertionError("unknown op should have been rejected")
    # non-addable (local) items are excluded from write payloads
    local = Track(1, "spotify:local:x:y:z:100", None, "Local File", "", "", 100000, True)
    assert not local.addable

    print("selftest: all checks passed")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _confirm(prompt: str) -> bool:
    """Ask y/n, but only when a human is actually at the keyboard.

    When stdin is a pipe (scripts, automation) there is nobody to answer, so this
    returns False and the caller keeps its non-interactive behaviour.
    """
    if not sys.stdin.isatty():
        return False
    try:
        answer = input(f"{prompt} [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("y", "yes")


_ASCII_MAP = str.maketrans({
    "●": "o", "○": "o", "·": ".", "─": "-", "▸": ">", "›": ">",
    "→": "->", "✓": "+", "✗": "x", "…": "...", "—": "-", "*": "*",
})


class _AsciiStream:
    """Wraps a stream and transliterates box-drawing glyphs for plain consoles."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        return self._stream.write(text.translate(_ASCII_MAP))

    def flush(self):
        return self._stream.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _configure_output() -> None:
    """Make output render on any console: UTF-8 where possible, ASCII fallback."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass

    if os.name != "nt":
        return

    codepage = 0
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleOutputCP(65001)   # UTF-8
        kernel32.SetConsoleCP(65001)
        codepage = int(kernel32.GetConsoleOutputCP())
    except Exception:  # noqa: BLE001
        codepage = 0

    if codepage != 65001:                    # console cannot do UTF-8: stay ASCII
        sys.stdout = _AsciiStream(sys.stdout)
        sys.stderr = _AsciiStream(sys.stderr)


def _console_hwnd():
    try:
        import ctypes

        return ctypes.windll.kernel32.GetConsoleWindow()
    except Exception:  # noqa: BLE001
        return 0


def _window_focused(hwnd) -> bool:
    try:
        import ctypes

        return bool(hwnd) and ctypes.windll.user32.GetForegroundWindow() == hwnd
    except Exception:  # noqa: BLE001
        return False


def cmd_voice_manual(args: argparse.Namespace, session: Session) -> int:
    """Speak, press Enter, and only what is in the buffer gets processed."""
    if getattr(args, "typed", False) or getattr(args, "check", False):
        return cmd_voice(args, session)

    try:
        import msvcrt
    except ImportError:  # pragma: no cover
        raise PlanError("voice needs a console; use 'voice --typed'") from None

    try:
        count = _refresh_voice_phrases(session)
        say_title("voice", f"ready · {count} playlists")
    except SpotifyError as exc:
        say_title("voice", "ready")
        print(f"  {warn('!')} playlist names unavailable: {muted(str(exc))}")

    print(f"  {muted('speak, then')} {value('[ENTER]')} {muted('to process')}   {muted('·')}   {value('[Q]')} {muted('to stop listening')}")
    print()

    trigger = HERE / "snapshots" / "process.trigger"
    trigger.parent.mkdir(parents=True, exist_ok=True)
    if trigger.exists():
        trigger.unlink()

    import queue
    import threading

    def pump(proc, sink):
        try:
            for raw in proc.stdout:
                sink.put(raw)
        except Exception:  # noqa: BLE001
            pass


    pending = {"action": None}

    def log_attempt(heard, action, outcome):
        try:
            path = HERE / "snapshots" / "voice-log.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "heard": heard,
                    "action": action,
                    "outcome": str(outcome),
                }, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def act(phrase):
        action = _match_phrase(phrase)

        if pending["action"]:
            wanted = pending["action"]
            pending["action"] = None
            if phrase.strip().lower().startswith(("confirm", "yes", "do it")):
                action = wanted
            else:
                print(f"  {muted('cancelled')}  {muted(wanted)}")
                log_attempt(phrase, wanted, "cancelled")
                return None
        if action in ("close", "skipqueued") and session.config.get("confirm_destructive", True):
            pending["action"] = action
            what = "close the curator" if action == "close" else "skip the queued track"
            print(f"  {warn('confirm')}  {muted('say')} {value('confirm')} {muted('to ' + what)}")
            log_attempt(phrase, action, "awaiting confirm")
            return None
        if action == "close":
            return "close"
        if action == "quit":
            return "pause"
        if not action:
            # not a command: maybe it is a song title from their own library
            found = _collection_lookup(phrase)
            if found:
                uri, label = found
                try:
                    _play_one_track(session, uri)
                    print(f"  {ok('▸')}  {muted(phrase)}  {muted('→')}  {ok('playing ' + label)}")
                    return None
                except SpotifyError as exc:
                    print(f"  {err('✗')}  {muted(phrase)}  {muted('→')}  {err(str(exc))}")
                    return None
            print(f"  {muted('heard')}  {phrase}  {muted('·')}  {muted('no action')}")
            return None
        if action == "player":
            cmd_player(args, session)
            return None
        if action == "help":
            print(f"  {muted('voice commands')}")
            print(f"  {rule()}")
            for group, phrases in voice_help():
                print(f"  {value(group.ljust(12))} {muted(' · '.join(phrases))}")
            return None
        try:
            if action.startswith("play:"):
                result = _play_named(session, action[5:])
            elif action.startswith("song:"):
                result = _play_song(session, action[5:])
            elif action.startswith("queue:"):
                result = _queue_song(session, action[6:])
            elif action.startswith("seek:"):
                result = _seek(session, int(action[5:]) * 1000)
            elif action.startswith("repeat:"):
                result = _repeat(session, action[7:])
            elif action.startswith("volset:"):
                result = _set_volume(session, int(action[7:]))
            elif action.startswith("mute:"):
                result = _mute(session, action[5:] == "1")
            elif action.startswith(("album:", "artist:")):
                kind, _, name = action.partition(":")
                result = _play_context_search(session, kind, name)
            else:
                result = _do(action, session)
            print(f"  {ok('▸')}  {muted(phrase)}  {muted('→')}  {ok(result)}")
        except (SpotifyError, PlanError) as exc:
            print(f"  {err('✗')}  {muted(phrase)}  {muted('→')}  {err(str(exc))}")
        return None

    idle_after = float(session.config.get("idle_seconds", 10))
    preload_local_stt(session.config)
    control = HERE / "snapshots" / "voice.control"
    control.parent.mkdir(parents=True, exist_ok=True)
    if control.exists():
        control.unlink()

    def enter_idle() -> bool:
        """Release the mic and wait. Returns True when the user wants to quit."""
        try:
            control.write_text("pause", encoding="utf-8")
        except OSError:
            pass
        print()
        status("○", "idle", "mic released  ·  [ENTER] to listen  ·  [Q] quits", paint=warn)
        while True:
            if msvcrt.kbhit():
                key = msvcrt.getwch()
                if key == "\x03" or key.lower() == "q":
                    return True
                try:
                    control.write_text("resume", encoding="utf-8")
                except OSError:
                    pass
                print(f"  {accent('›')} {muted('listening')}")
                return False
            time.sleep(0.02)

    while True:
        cloud = bool((session.config.get("cloud_stt") or {}).get("api_key"))
        local = bool((session.config.get("local_stt") or {}).get("enabled"))
        proc = _start_listener(
            int(session.config.get("mic_device", 0)),
            auto=True,
            control=control,
            threshold=int(session.config.get("voice_threshold", 900)),
            silence_ms=int(session.config.get("voice_silence_ms", 450)),
            min_speech_ms=int(session.config.get("voice_min_speech_ms", 150)),
            buffer_seconds=int(session.config.get("voice_buffer_seconds", 8)),
            emit_wav=cloud or local,
        )
        lines: "queue.Queue" = queue.Queue()
        threading.Thread(target=pump, args=(proc, lines), daemon=True).start()
        paused = False
        quit_now = False
        print(
            f"  {accent('●')}  {muted('recording')}  {muted('·')}  "
            f"{value('[ESC]')} {muted('stops listening')}  {muted('·')}  "
            f"{muted('type a command +')} {value('[ENTER]')}"
        )
        typed = ""
        low_runs = 0         # consecutive silent fires, for the audio sanity warning
        warned = False
        typing_hold = 0.0        # idle is held off for 30s after a keystroke
        last = time.time()
        try:
            while True:
                try:
                    line = lines.get(timeout=0.02)   # poll keys at ~50 Hz so typing feels instant
                except queue.Empty:
                    if time.time() - last > idle_after and time.time() > typing_hold:
                        if enter_idle():
                            quit_now = True
                            break
                        last = time.time()
                        continue
                    if proc.poll() is not None:
                        break
                    if msvcrt.kbhit():
                        key = msvcrt.getwch()
                        if key == "\x03":
                            raise KeyboardInterrupt
                        if key == "\x1b":            # Esc -> idle (mic released), not quit
                            if enter_idle():
                                quit_now = True
                                break
                            last = time.time()
                            continue
                        if key in ("\r", "\n"):
                            text = typed.strip()
                            typed = ""
                            typing_hold = 0.0      # line finished: idle timer live again
                            print()
                            if text:
                                if text.lower() in ("q", "quit", "exit"):
                                    quit_now = True
                                    break
                                outcome = act(text)
                                if outcome == "close":
                                    return 0
                            continue
                        if key == "\b":
                            if typed:
                                typed = typed[:-1]
                                sys.stdout.write("\b \b")
                                sys.stdout.flush()
                            typing_hold = time.time() + 30
                            last = time.time()
                            continue
                        if key.isprintable():
                            typed += key
                            sys.stdout.write(key)
                            sys.stdout.flush()
                            typing_hold = time.time() + 30   # don't idle while typing
                            last = time.time()
                    continue
                last = time.time()
                line = line.strip()
                if line.startswith("LEVEL="):
                    value_text = line[6:].strip()
                    low_runs = low_runs + 1 if value_text.isdigit() and int(value_text) < 120 else 0
                    if low_runs == 3 and not warned:
                        warned = True
                        print(f"  {warn('no audio detected')}  {muted('check the mic device or mute')}")
                    continue
                if line.startswith("WAV="):
                    clip = Path(line[4:].strip())
                    hotwords = hotword_titles()   # bias towards the user's own songs
                    spoken = (_local_transcribe(clip, session.config, hotwords)
                              or _cloud_transcribe(clip, session.config, hotwords))
                    if spoken:
                        outcome = act(spoken)
                        log_attempt(spoken, _match_phrase(spoken), outcome)
                        if outcome == "close":
                            return 0
                        if outcome == "pause":
                            paused = True
                            break
                    continue
                if not line or line in ("END", "PAUSED", "RESUMED"):
                    continue
                if line.startswith("DICT="):
                    line = line[5:].strip()
                    if not line:
                        continue
                if typed:
                    # A typed line is mid-entry: say nothing at all. Printing here
                    # lands in the middle of the user's line and looks like an
                    # interruption, because a console cannot redraw the buffer.
                    continue
                low = line.lower()
                if "exception" in low or line.startswith(("At ", "Add-Type", "+")):
                    if not typed:
                        print(f"  {err('listener')}  {muted(line[:120])}")
                    continue
                outcome = act(line)
                log_attempt(line, _match_phrase(line), outcome)
                if outcome == "close":
                    return 0
                if outcome == "pause":
                    paused = True
                    break
        except KeyboardInterrupt:
            break
        finally:
            if proc.poll() is None:
                proc.terminate()
        if quit_now or not paused:
            break

        print()
        status("○", "idle", f"mic released after {int(idle_after)}s  ·  [ENTER] to listen  ·  [Q] quits", paint=warn)
        hwnd = _console_hwnd()
        was_focused = _window_focused(hwnd)
        resume = False
        quit_here = False
        while True:
            if msvcrt.kbhit():
                key = msvcrt.getwch()
                if key == "\x03" or key.lower() == "q":
                    quit_here = True
                    break
                resume = True
                break
            now = _window_focused(hwnd)
            if now and not was_focused:   # window regained focus -> listen again
                resume = True
                break
            was_focused = now
            time.sleep(0.2)
        if quit_here:
            break
        if resume:
            print(f"  {accent('›')} {muted('resuming')}")
            print()

    print(f"  {muted('closed')}  {muted('microphone released')}")
    return 0


HELP_GROUPS = [
    ("playback", [
        ("player", "what is playing now"),
        ("play / pause", "transport"),
        ("next / prev", "skip"),
        ("replay", "replay the last song from the start"),
        ("like [--remove]", "like or unlike the playing track"),
        ("volume --set 40 | --down", "change volume"),
        ("shuffle on|off", "toggle shuffle"),
    ]),
    ("voice", [
        ("voice [--typed] [--check]", "listen for spoken commands"),
        ("mic [--seconds N]", "test the microphone and recogniser"),
    ]),
    ("your music", [
        ("query \"text\" [--online]", "search your own collection"),
        ("playlists", "list your playlists"),
        ("show NAME [--json F]", "print a playlist's tracks"),
        ("search QUERY", "search the Spotify catalog"),
        ("song QUERY", "play a song by name"),
    ]),
    ("edit playlists", [
        ("create --file F", "build a playlist from a recipe"),
        ("plan NAME --file F", "preview an edit"),
        ("apply NAME --file F --yes", "apply an edit (backs up first)"),
        ("undo NAME --yes", "restore a backup"),
    ]),
    ("stats", [
        ("now", "what is playing (stats.fm)"),
        ("sync", "append new plays to the log"),
        ("playstats", "summarise the play log"),
        ("collect", "cache library, playlists, ranking"),
        ("alltime --top 100", "score an all-time top-N"),
    ]),
    ("setup", [
        ("launch", "start Spotify, Toastify and voice"),
        ("window", "maximise Spotify on the second display"),
        ("login", "authorise or re-authorise"),
        ("logout", "disconnect: delete the stored login token"),
        ("erase", "delete all data Curator stored on this PC"),
        ("me", "account check"),
        ("selftest", "offline engine tests"),
        ("update [--check]", "install the newest version (keeps your data)"),
    ]),
]


class _HelpAction(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):  # noqa: D401
        say_title("curator")
        for group, items in HELP_GROUPS:
            print(f"  {muted(group)}")
            for command, desc in items:
                print(f"    {value(command.ljust(30))} {muted(desc)}")
            print()
        print(f"  {muted('py -3 curator.py <command> [--help]')}")
        print()
        parser.exit()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curator.py",
        add_help=False,
        description="Feedback-driven Spotify playlist editing. Previews every change and backs up before writing.",
    )
    parser.add_argument("-h", "--help", action=_HelpAction, help="show this help")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_login = sub.add_parser("login", help="authorize this tool with your Spotify account")
    p_login.add_argument("--timeout", type=int, default=300, help="seconds to wait for browser approval")

    sub.add_parser("me", help="show the signed-in account and plan")

    p_playlists = sub.add_parser("playlists", help="list your playlists and their ids")
    p_playlists.add_argument("--limit", type=int, default=None)

    p_create = sub.add_parser("create", help="create a new playlist from a recipe file")
    p_create.add_argument("--file", required=True, help="path to the playlist recipe JSON")
    p_create.add_argument("--yes", action="store_true", help="actually create the playlist")
    p_create.add_argument(
        "--allow-duplicate",
        action="store_true",
        help="allow a second playlist with the same name",
    )
    p_create.add_argument(
        "--no-prefix",
        action="store_true",
        help='skip the configured description note (for example "Another banger...")',
    )
    p_create.add_argument(
        "--allow-public",
        action="store_true",
        help="permit a recipe that asks for a public playlist",
    )

    sub.add_parser("now", help="what is playing right now (via stats.fm)")

    p_mic = sub.add_parser("mic", help="test whether the default microphone is delivering audio")
    p_mic.add_argument("--seconds", type=int, default=6)

    sub.add_parser("launch", help="start Spotify, Toastify and (optionally) voice in one process")

    p_query = sub.add_parser("query", help="search your own collection for songs")
    p_query.add_argument("term")
    p_query.add_argument("--limit", type=int, default=12)
    p_query.add_argument("--online", action="store_true", help="also show Spotify catalog matches")
    p_query.add_argument("--source", default="snapshots/collection.json")

    sub.add_parser("window", help="restore, move and maximise the Spotify window on the second display")
    sub.add_parser("doctor", help="check python, dependencies, model, token and audio setup")
    sub.add_parser("skips", help="songs skipped most often, from the local logs")
    p_backup = sub.add_parser("backup", help="zip the code so a change can be reverted")
    p_backup.add_argument("--note", default="", help="short label stored in the archive name")
    p_rollback = sub.add_parser("rollback", help="restore code from a backup")
    p_rollback.add_argument("--list", action="store_true", help="list backups and exit")
    p_rollback.add_argument("--file", default="", help="restore this archive instead of the newest")
    p_rollback.add_argument("--yes", action="store_true", help="skip the confirmation prompt")

    p_update = sub.add_parser("update", help="install the newest version from GitHub (keeps your settings)")
    p_update.add_argument("--check", action="store_true", help="only report whether a newer version exists")

    sub.add_parser("player", help="Spotify playback state: track, device, volume")
    for name, text in (
        ("play", "resume playback"),
        ("pause", "pause playback"),
        ("next", "skip to the next track"),
        ("prev", "go back a track"),
        ("replay", "replay the last song from the start"),
    ):
        sub.add_parser(name, help=text)

    p_like = sub.add_parser("like", help="like (or unlike) the track that is playing")
    p_like.add_argument("--remove", action="store_true", help="unlike instead")

    p_vol = sub.add_parser("volume", help="change volume")
    p_vol.add_argument("--set", type=int, default=None, help="absolute percentage 0-100")
    p_vol.add_argument("--down", action="store_true", help="lower instead of raise")

    p_shuf = sub.add_parser("shuffle", help="shuffle on or off")
    p_shuf.add_argument("state", choices=["on", "off"])

    p_song = sub.add_parser("song", help="search for a track and play it")
    p_song.add_argument("query")

    p_voice = sub.add_parser("voice", help="listen for spoken commands")
    p_voice.add_argument("--typed", action="store_true", help="read commands from the keyboard instead")
    p_voice.add_argument("--check", action="store_true", help="verify the listener setup and exit")

    p_sync = sub.add_parser("sync", help="append new plays from stats.fm to a local log")
    p_sync.add_argument("--out", default=str(PLAYS_PATH))
    p_sync.add_argument("--every", type=int, default=0, help="keep polling every N seconds (Ctrl+C to stop)")

    p_pstats = sub.add_parser("playstats", help="summarise the local play log")
    p_pstats.add_argument("--source", default=str(PLAYS_PATH))

    p_collect = sub.add_parser("collect", help="cache your library, playlists and affinity ranking")
    p_collect.add_argument("--out", default="snapshots/collection.json")

    p_alltime = sub.add_parser("alltime", help="score an all-time top-N from a collection snapshot")
    p_alltime.add_argument("--source", default="snapshots/collection.json")
    p_alltime.add_argument("--top", type=int, default=100)
    p_alltime.add_argument("--name", default="All-Time Top 100")
    p_alltime.add_argument("--w-saved", type=float, default=300.0, help="weight for being in Liked Songs")
    p_alltime.add_argument("--w-playlist", type=float, default=60.0, help="weight per owned playlist containing it")
    p_alltime.add_argument("--w-rank", type=float, default=200.0, help="weight for Spotify's long-term rank (scaled to 0..1)")
    p_alltime.add_argument("--details", default="snapshots/alltime-top.json")
    p_alltime.add_argument("--recipe", default="snapshots/alltime-recipe.json")

    sub.add_parser("logout", help="disconnect: delete the stored login token")
    p_erase = sub.add_parser("erase", help="delete all data Curator stored on this PC")
    p_erase.add_argument("--all", action="store_true",
                         help="also delete config.json and appearance.json")
    p_erase.add_argument("--yes", action="store_true", help="skip the confirmation")

    p_show = sub.add_parser("show", help="print a playlist's tracks")
    p_show.add_argument("playlist")
    p_show.add_argument("--json", metavar="FILE", help="also write the playlist to a JSON file")

    p_search = sub.add_parser("search", help="search the catalog for a track")
    p_search.add_argument("query")

    for name, help_text in (
        ("plan", "preview an edit plan without writing"),
        ("apply", "apply an edit plan (backs up first)"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("playlist", nargs="?", help="playlist id, uri, url, or name")
        p.add_argument("--file", required=True, help="path to the edit plan JSON")
        p.add_argument("--summary", action="store_true", help="hide the full resulting order")
        if name == "plan":
            p.add_argument("--json", metavar="FILE", help="also write the resulting order to a file")
        if name == "apply":
            p.add_argument("--yes", action="store_true", help="actually write the changes")
            p.add_argument("--drop-local", action="store_true", help="allow dropping local/unavailable items")

    p_undo = sub.add_parser("undo", help="restore a playlist from its most recent backup")
    p_undo.add_argument("playlist")
    p_undo.add_argument("--yes", action="store_true", help="actually restore")
    p_undo.add_argument("--settings", action="store_true", help="also restore name/description/visibility")

    sub.add_parser("selftest", help="verify the edit engine offline")
    return parser


def require_windows() -> None:
    """Windows 10 or newer only - the capture, hook and window code is all Win32."""
    if os.name != "nt":
        raise SystemExit("Curator needs Windows 10 or newer.")
    version = sys.getwindowsversion()
    if version.major < 10:
        raise SystemExit(f"Curator needs Windows 10 or newer (this is Windows {version.major}).")


def main(argv: Optional[list[str]] = None) -> int:
    require_windows()
    _configure_output()
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "selftest":
            return _selftest()
        # Disconnect and erase must work even when nothing is configured or the
        # saved login is broken, so they run before the config is loaded.
        if args.cmd == "logout":
            return cmd_logout(args)
        if args.cmd == "erase":
            return cmd_erase(args)
        config = load_config()
        if args.cmd == "login":
            return cmd_login(args, config)
        # These commands never touch the API; don't pay for token loading.
        no_auth = {"launch", "window", "alltime", "playstats", "mic", "doctor",
                   "skips", "backup", "rollback", "update"}
        session = None if args.cmd in no_auth else Session(config)
        handlers = {
            "me": cmd_me,
            "playlists": cmd_playlists,
            "now": cmd_now,
            "mic": cmd_mic,
            "launch": cmd_launch,
            "window": cmd_window,
            "query": cmd_query,
            "player": cmd_player,
            "play": _simple("play"),
            "pause": _simple("pause"),
            "next": _simple("next"),
            "prev": _simple("prev"),
            "replay": _simple("replay"),
            "like": cmd_like,
            "volume": cmd_volume,
            "shuffle": cmd_shuffle,
            "voice": cmd_voice_manual,
            "song": lambda a, s: (print(_play_song(s, a.query)) or 0),
            "sync": cmd_sync,
            "playstats": cmd_playstats,
            "skips": cmd_skips,
            "doctor": cmd_doctor,
            "backup": cmd_backup,
            "rollback": cmd_rollback,
            "update": cmd_update,
            "collect": cmd_collect,
            "alltime": cmd_alltime,
            "create": cmd_create,
            "show": cmd_show,
            "search": cmd_search,
            "plan": cmd_plan,
            "apply": cmd_apply,
            "undo": cmd_undo,
        }
        return handlers[args.cmd](args, session)
    except PlanError as exc:
        print(f"\nPlan problem: {exc}", file=sys.stderr)
        return 1
    except AuthError as exc:
        print(f"\nAuthentication needed: {exc}", file=sys.stderr)
        return 2
    except SpotifyError as exc:
        print(f"\nSpotify error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
