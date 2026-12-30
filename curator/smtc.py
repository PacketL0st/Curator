"""Windows media-session (SMTC) now-playing source - zero Spotify API calls.

Windows exposes every media app's "now playing" through the System Media
Transport Controls API (Windows.Media.Control). Spotify, Spotifast and Mystify
all publish there: title, artist, album, play/pause state and the position in
the track - and they raise an event the moment any of that changes.

Reading it costs a few local WinRT calls and no Spotify Web API requests, so
Curator can stop asking /me/player on a timer and simply be told instead. The
API poller in curator_gui.py stays as the automatic fallback when this is not
available (winrt missing, player closed, old Windows).

What the media session does NOT carry stays on the API: the track URI (cover
link-back, skip log, undo), the cover URL, volume, shuffle/repeat and Spotify's
skip restrictions - see CuratorApp._api_enrich.

The winrt package is optional: if it is missing, available() is False,
latest() stays None and the caller keeps polling the API exactly as before.

Threading: start() spawns one daemon thread running an asyncio loop (the WinRT
API is async). WinRT delivers its events on a worker thread of its own, so the
handlers only poke the loop awake; every probe runs on the loop thread, and
latest() hands out a copy under a lock.
"""

from __future__ import annotations

import asyncio
import threading
import time

# A media session belongs to Curator's player when its app id says so:
#   Spotify desktop  "Spotify.exe" / "SpotifyAB.SpotifyMusic_...!Spotify"
#   Spotifast        "spotifast.exe"
#   Mystify          "Mystify.exe"
PLAYER_MARKERS = ("spotify", "spotifast", "mystify")

CLOSED = 0             # GlobalSystemMediaTransportControlsSessionPlaybackStatus.CLOSED
PLAYING = 4            # ...PLAYING (5 is PAUSED, 3 STOPPED)
TICK = 1.0             # s: local re-read between events (no API calls)
SEEK_JUMP_MS = 1500    # a position this far from the expected one is a seek


def player_kind(aumid: str) -> str:
    """'spotifast', 'mystify', 'spotify' or '' for a session's app id."""
    text = str(aumid or "").lower()
    return next((marker for marker in PLAYER_MARKERS if marker in text), "")


def available() -> bool:
    """True when the winrt media-control projection can be imported."""
    try:
        from winrt.windows.media.control import (  # noqa: F401
            GlobalSystemMediaTransportControlsSessionManager,
        )
    except Exception:  # noqa: BLE001 - ImportError or a broken WinRT runtime
        return False
    return True


def _ms(delta) -> int:
    """timedelta -> whole milliseconds (0 for None)."""
    try:
        return int(round(delta.total_seconds() * 1000))
    except Exception:  # noqa: BLE001 - missing timeline
        return 0


def _status_code(info) -> int:
    """Playback status as its integer value (0 closed ... 4 playing ... 5 paused)."""
    try:
        status = info.playback_status
        return int(getattr(status, "value", status))
    except Exception:  # noqa: BLE001 - a session that is closing
        return CLOSED


def _control(info, name: str) -> bool:
    """One of the session's playback control flags (default True)."""
    try:
        controls = info.controls
        return bool(getattr(controls, name)) if controls is not None else True
    except Exception:  # noqa: BLE001 - no controls reported
        return True


async def _manager():
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager,
    )
    return await Manager.request_async()


class SmtcSource:
    """Reads one Windows media session (Spotify / Spotifast / Mystify).

    snapshot() keys: aumid, title, artists, album, playing, progress_ms,
    total_ms, can_prev, can_next, key (title, artist, album), version.
    `version` only changes when the card would change: another track, a
    play/pause flip, or a seek - so an unchanged version means "nothing new".
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snap: "dict | None" = None
        self._version = 0
        self._status = "not started"
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._on_change = None
        self._loop = None
        self._wake_async = None
        self._thread = None
        self._bound: dict = {}        # aumid -> session that already has our handlers
        self._handlers: list = []     # keeps the callback objects alive
        # position anchor: the session's timeline only moves on play/pause/seek
        # (observed: Spotifast held its play-point position for 7 s of playback
        # and jumped to the real value on pause), so while playing the position
        # is anchored once and extrapolated locally; a jump re-anchors it.
        self._key = None
        self._playing = False
        self._anchor_pos = 0
        self._anchor_raw = 0
        self._anchor_at = 0.0
        self._shot_progress = 0
        self._shot_at = 0.0
        self._last_total = 0

    # ------------------------------------------------------------ public
    def start(self, on_change=None) -> bool:
        """Start the watcher thread. False when winrt is not installed."""
        self._on_change = on_change
        if not available():
            self._status = "winrt not installed"
            self._ready.set()
            return False
        self._thread = threading.Thread(target=self._run, name="smtc", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Ask the watcher to end (the thread is a daemon, so this never blocks)."""
        self._stop.set()
        self._poke()

    def wait_ready(self, timeout: float = 1.0) -> None:
        """Block until the first probe has finished (at most `timeout` seconds)."""
        self._ready.wait(timeout)

    def latest(self) -> "dict | None":
        """A copy of the latest snapshot, or None when no player session is bound."""
        with self._lock:
            return dict(self._snap) if self._snap is not None else None

    def status(self) -> str:
        with self._lock:
            return self._status

    # ------------------------------------------------------------ thread
    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as exc:  # noqa: BLE001 - the API poller takes over
            with self._lock:
                self._status = f"stopped: {type(exc).__name__}: {exc}"
        finally:
            self._ready.set()

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake_async = asyncio.Event()
        manager = await _manager()
        if manager is None:
            with self._lock:
                self._status = "no media-session manager"
            return
        self._bind_manager(manager)
        while not self._stop.is_set():
            try:
                await self._probe(manager)
            except Exception as exc:  # noqa: BLE001 - a failed probe retries next tick
                with self._lock:
                    self._status = f"probe error: {type(exc).__name__}: {exc}"
            self._ready.set()
            self._wake_async.clear()
            try:
                await asyncio.wait_for(self._wake_async.wait(), timeout=TICK)
            except asyncio.TimeoutError:
                pass

    def _poke(self) -> None:
        """Wake the loop from any thread (WinRT event handler or stop())."""
        loop, wake = self._loop, self._wake_async
        if loop is None or wake is None:
            return
        try:
            loop.call_soon_threadsafe(wake.set)
        except RuntimeError:  # loop already closed
            pass

    def _bind_manager(self, manager) -> None:
        handler = self._on_event
        self._handlers.append(handler)
        try:
            manager.add_current_session_changed(handler)
            manager.add_sessions_changed(handler)
        except Exception:  # noqa: BLE001 - events are an optimisation, not a need
            pass

    def _on_event(self, *_args) -> None:
        self._poke()

    def _bind_session(self, session) -> None:
        aumid = str(getattr(session, "source_app_user_model_id", "") or "")
        if aumid in self._bound:
            return
        handler = self._on_event
        try:
            session.add_media_properties_changed(handler)
            session.add_playback_info_changed(handler)
            session.add_timeline_properties_changed(handler)
        except Exception:  # noqa: BLE001 - the TICK re-read still sees every change
            return
        self._handlers.append(handler)
        self._bound[aumid] = session

    def _pick(self, manager):
        """The player session to follow: playing first, then Windows' current one."""
        try:
            sessions = [s for s in (manager.get_sessions() or [])
                        if player_kind(getattr(s, "source_app_user_model_id", ""))]
        except Exception:  # noqa: BLE001 - the session list is mid-change: retry
            return None
        if not sessions:
            return None
        try:
            current = manager.get_current_session()
        except Exception:  # noqa: BLE001
            current = None
        current_id = str(getattr(current, "source_app_user_model_id", "") or "")

        def rank(pair):
            index, session = pair
            aumid = str(getattr(session, "source_app_user_model_id", "") or "")
            try:
                playing = _status_code(session.get_playback_info()) == PLAYING
            except Exception:  # noqa: BLE001
                playing = False
            return (0 if playing else 1, 0 if aumid == current_id else 1, index)

        return min(enumerate(sessions), key=rank)[1]

    async def _probe(self, manager) -> None:
        session = self._pick(manager)
        if session is None:
            self._store(None, "no player session")
            return
        self._bind_session(session)
        aumid = str(session.source_app_user_model_id or "")
        info = session.get_playback_info()
        code = _status_code(info)
        if code == CLOSED:
            self._store(None, f"session closed ({aumid})")
            return
        props = await session.try_get_media_properties_async()
        if props is None:
            self._store(None, f"no media properties ({aumid})")
            return
        timeline = session.get_timeline_properties()
        playing = code == PLAYING
        title = str(props.title or "").strip()
        artist = str(props.artist or "").strip()
        album = str(props.album_title or "").strip()
        key = (title, artist, album)
        start_ms = _ms(timeline.start_time) if timeline is not None else 0
        total_ms = max(0, _ms(timeline.end_time) - start_ms) if timeline is not None else 0
        raw = max(0, _ms(timeline.position) - start_ms) if timeline is not None else 0
        if total_ms:
            raw = min(raw, total_ms)
        now = time.monotonic()
        if key != self._key:
            self._anchor(raw, now)                   # new track: anchor at its start
        elif playing:
            # Spotifast keeps its timeline snapshot frozen while playing (it only
            # moves on play / pause / seek), so a raw value that simply did not
            # move is NOT a seek - re-anchoring to it would walk the position
            # backwards. Re-anchor only when the player publishes a new raw
            # position that disagrees with the extrapolation (a real seek), or
            # playback has just resumed (anchor = where it resumed from).
            expected = self._anchor_pos + (now - self._anchor_at) * 1000.0
            moved = abs(raw - self._anchor_raw) > SEEK_JUMP_MS
            if not self._playing or (moved and abs(raw - expected) > SEEK_JUMP_MS):
                self._anchor(raw, now)
        else:
            self._anchor(raw, now)                   # paused: the snapshot is the truth
        progress = int(self._anchor_pos + (now - self._anchor_at) * 1000.0) if playing else int(raw)
        if total_ms:
            progress = min(progress, total_ms)
        snap = {
            "aumid": aumid,
            "title": title,
            "artists": artist,
            "album": album,
            "playing": playing,
            "progress_ms": max(0, progress),
            "total_ms": total_ms,
            "can_prev": _control(info, "is_previous_enabled"),
            "can_next": _control(info, "is_next_enabled"),
            "key": key,
        }
        self._store(snap, f"bound: {aumid}")

    def _anchor(self, raw: int, now: float) -> None:
        self._anchor_pos = raw
        self._anchor_raw = raw
        self._anchor_at = now

    def _is_change(self, snap: dict, now: float) -> bool:
        """Would the card change? Another track, play/pause flip, or a seek."""
        prev = self._snap
        if prev is None:
            return True
        if (snap["key"] != prev["key"] or snap["playing"] != prev["playing"]
                or snap["total_ms"] != prev["total_ms"]):
            return True
        expected = self._shot_progress
        if prev["playing"]:
            expected += (now - self._shot_at) * 1000.0
        return abs(snap["progress_ms"] - expected) > SEEK_JUMP_MS

    def _store(self, snap: "dict | None", status: str) -> None:
        changed = False
        now = time.monotonic()
        with self._lock:
            self._status = status
            if snap is None:
                if self._snap is not None:
                    self._snap = None
                    self._version += 1
                    changed = True
                    self._key = None
            else:
                if self._is_change(snap, now):
                    self._version += 1
                    changed = True
                snap["version"] = self._version
                self._snap = snap
                self._key = snap["key"]
                self._playing = snap["playing"]
                self._last_total = snap["total_ms"]
                self._shot_progress = snap["progress_ms"]
                self._shot_at = now
        if changed and self._on_change is not None:
            try:
                self._on_change()
            except Exception:  # noqa: BLE001 - a callback must never kill the watcher
                pass
