"""Engine tests: quota, tokens, pagination, docs/help, seek, library, update, privacy."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import curator as sc  # noqa: E402


class QuotaLockTests(unittest.TestCase):
    """A long 429 lock (Spotify quota) must fail fast, not retry every 15 s."""

    def make_session(self):
        return sc.Session({"client_id": "x"},
                          {"access_token": "t", "refresh_token": "r",
                           "expires_at": time.time() + 3600})

    def fake_429(self, retry_after):
        body = io.BytesIO(b'{"error": {"status": 429, "message": "Too many requests", '
                         b'"reason": "QUOTA_EXCEEDED"}}')
        return urllib.error.HTTPError("https://api.spotify.com/v1/me/player", 429,
                                      "Too Many Requests", {"Retry-After": str(retry_after)},
                                      body)

    def test_long_retry_after_is_respected_not_clamped(self):
        self.assertEqual(sc._retry_after(self.fake_429(26832)), 26832)
        self.assertEqual(sc._retry_after(self.fake_429(3)), 3)

    def test_quota_lock_fails_fast_and_remembers_the_wait(self):
        calls = []
        session = self.make_session()
        body = (b'{"error": {"status": 429, "message": "Too many requests", '
                b'"reason": "QUOTA_EXCEEDED"}}')

        def fake_send(method, url, headers, data):
            calls.append(url)
            return 429, {"Retry-After": "26832"}, body

        session._send = fake_send
        started = time.monotonic()
        with self.assertRaises(sc.SpotifyError) as caught:
            session.request("PUT", "/me/player/play", body={})
        self.assertLess(time.monotonic() - started, 1.0,
                        "must not sleep inside a quota lock")
        self.assertIn("rate limit", str(caught.exception).lower())
        self.assertIn("try again in", str(caught.exception))
        # every later call fails immediately without touching the API again
        with self.assertRaises(sc.SpotifyError):
            session.request("GET", "/me/player")
        self.assertEqual(len(calls), 1)

    def test_medium_retry_after_is_treated_as_a_lock_too(self):
        # 15 s used to sleep and retry up to four times (~60 s hang) before
        # failing; a voice command must get the wait immediately instead.
        calls = []
        session = self.make_session()
        body = (b'{"error": {"status": 429, "message": "Too many requests", '
                b'"reason": "QUOTA_EXCEEDED"}}')

        def fake_send(method, url, headers, data):
            calls.append(url)
            return 429, {"Retry-After": "15"}, body

        session._send = fake_send
        started = time.monotonic()
        with self.assertRaises(sc.SpotifyError) as caught:
            session.request("PUT", "/me/player/play", body={})
        self.assertLess(time.monotonic() - started, 0.5,
                        "must not sleep for a 15 s Retry-After")
        self.assertIn("try again in 15 s", str(caught.exception))
        self.assertEqual(len(calls), 1, "must not send the request again")
        with self.assertRaises(sc.SpotifyError):
            session.request("GET", "/me/player")
        self.assertEqual(len(calls), 1, "the lock is remembered by the session")

    def test_short_429_gets_one_retry_then_fails_fast(self):
        calls: list = []
        sleeps: list[float] = []
        session = self.make_session()
        body = (b'{"error": {"status": 429, "message": "Too many requests", '
                b'"reason": "RATE_LIMITED"}}')

        def fake_send(method, url, headers, data):
            calls.append(url)
            return 429, {"Retry-After": "2"}, body

        real_sleep = sc.time.sleep
        sc.time.sleep = sleeps.append
        try:
            session._send = fake_send
            with self.assertRaises(sc.SpotifyError):
                session.request("GET", "/me/player")
        finally:
            sc.time.sleep = real_sleep
        self.assertEqual(len(calls), 2, "one short retry, then stop")
        self.assertEqual(sleeps, [2], "only the small blip is slept through")

    def test_wait_text_reads_naturally(self):
        self.assertEqual(sc._wait_text(45), "45 s")
        self.assertEqual(sc._wait_text(600), "10 min")
        self.assertEqual(sc._wait_text(26832), "7 h 27 min")


class KeepAliveTests(unittest.TestCase):
    """Session reuses one HTTPS connection to Spotify instead of a new TLS
    handshake per call (~200 ms -> ~65 ms per API call on this PC)."""

    def make_session(self):
        return sc.Session({"client_id": "x"},
                          {"access_token": "t", "refresh_token": "r",
                           "expires_at": time.time() + 3600})

    @staticmethod
    def fake_connection_class(made, fail_on_call=None):
        class FakeResp:
            status = 200
            will_close = False
            headers = {"Content-Type": "application/json"}

            def getheader(self, name, default=None):
                return default

            def read(self):
                return b'{"ok": true}'

        class FakeConn:
            def __init__(self, host, timeout=None):
                self.host = host
                self.sent = []
                self.closed = False
                made.append(self)

            def request(self, method, target, body=None, headers=None):
                self.sent.append((method, target))
                if fail_on_call and len(made) == 1 and len(self.sent) == fail_on_call:
                    raise ConnectionResetError("stale keep-alive socket")

            def getresponse(self):
                return FakeResp()

            def close(self):
                self.closed = True

        return FakeConn

    def test_second_call_reuses_the_pooled_connection(self):
        made = []
        original = sc.http.client.HTTPSConnection
        sc.http.client.HTTPSConnection = self.fake_connection_class(made)
        try:
            session = self.make_session()
            first = session.request("GET", "/me/player")
            second = session.request("GET", "/me/player")
        finally:
            sc.http.client.HTTPSConnection = original
        self.assertEqual(first, {"ok": True})
        self.assertEqual(second, {"ok": True})
        self.assertEqual(len(made), 1, "second call must reuse the pooled connection")
        self.assertEqual(made[0].host, "api.spotify.com")
        self.assertEqual(made[0].sent, [("GET", "/v1/me/player"), ("GET", "/v1/me/player")])
        self.assertFalse(made[0].closed)

    def test_stale_pooled_connection_is_retried_once_on_a_fresh_one(self):
        made = []
        original = sc.http.client.HTTPSConnection
        sc.http.client.HTTPSConnection = self.fake_connection_class(made, fail_on_call=2)
        try:
            session = self.make_session()
            self.assertEqual(session.request("GET", "/me/player"), {"ok": True})
            self.assertEqual(session.request("GET", "/me/player"), {"ok": True})
        finally:
            sc.http.client.HTTPSConnection = original
        self.assertEqual(len(made), 2, "one stale socket, then one fresh connection")
        self.assertTrue(made[0].closed, "the dead socket must not go back in the pool")


class PagedTests(unittest.TestCase):
    """_paged fetches the offset pages in parallel and keeps their order."""

    def test_pages_run_in_parallel_and_keep_order(self):
        lock = threading.Lock()
        state = {"active": 0, "peak": 0}
        calls = []

        class FakeSession:
            def request(self, method, path, params=None, **kw):
                with lock:
                    calls.append(params["offset"])
                    state["active"] += 1
                    state["peak"] = max(state["peak"], state["active"])
                time.sleep(0.03)
                with lock:
                    state["active"] -= 1
                start = params["offset"]
                end = min(start + params["limit"], 100)
                return {"items": [{"n": n} for n in range(start, end)], "total": 100}

        seen = []
        out = sc._paged(FakeSession(), "/x", {"limit": 25},
                        progress=lambda got, total: seen.append((got, total)))
        self.assertEqual([row["n"] for row in out], list(range(100)))
        self.assertEqual(sorted(calls), [0, 25, 50, 75])
        self.assertGreaterEqual(state["peak"], 2, "pages must be fetched concurrently")
        self.assertEqual(seen[-1], (100, 100))

    def test_a_failed_page_keeps_the_rest(self):
        class FlakySession:
            def request(self, method, path, params=None, **kw):
                start = params["offset"]
                if start == 25:
                    raise sc.SpotifyError("boom", 500)
                end = min(start + params["limit"], 75)
                return {"items": [{"n": n} for n in range(start, end)], "total": 75}

        out = sc._paged(FlakySession(), "/x", {"limit": 25})
        self.assertEqual([row["n"] for row in out], list(range(0, 25)) + list(range(50, 75)))


class TokenLockTests(unittest.TestCase):
    """Threads hitting an expired token at once must refresh it exactly once."""

    def test_only_one_refresh_happens_for_concurrent_callers(self):
        session = sc.Session({"client_id": "x"},
                             {"access_token": "old", "refresh_token": "r",
                              "expires_at": time.time() - 60})
        calls: list = []

        def fake_token_request(payload):
            calls.append(payload)
            time.sleep(0.05)               # a second thread would race in here
            return {"access_token": "new", "expires_in": 3600}

        old_request, old_save = sc._token_request, sc.save_token
        sc._token_request = fake_token_request
        sc.save_token = lambda token: None      # never touch the real token file
        try:
            got: list = []
            threads = [threading.Thread(target=lambda: got.append(session.access_token()))
                       for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
        finally:
            sc._token_request, sc.save_token = old_request, old_save
        self.assertEqual(got, ["new"] * 4)
        self.assertEqual(len(calls), 1, "the token must be refreshed once, not once per thread")


#: One verified phrase per help group, so the docs cannot drift from the matcher.
DOCUMENTED = {
    "playback": ("next", "next"),
    "music": ("play song [song]", "song:[song]"),
    "mix": ("mix 12 [song]", "mix:[song]|12|queue"),
    "undo": ("undo", "undo"),
    "queue": ("queue [song]", "queue:[song]"),
    "volume": ("volume 50", "volset:50"),
    "seek": ("skip ahead 30", "seek:+30"),
    "repeat": ("repeat song", "repeat:track"),
    "likes": ("like this", "like"),
    "shuffle": ("shuffle on", "shuffleon"),
    "info": ("what is playing", "player"),
    "app": ("commands", "help"),
}


class DocsMatchBehaviourTests(unittest.TestCase):
    """Every group shown in the Commands panel must actually work."""

    def test_no_help_group_is_missing_a_sample(self):
        groups = {name for name, _examples in sc.COMMAND_HELP}
        self.assertEqual(groups - set(DOCUMENTED), set(), "add a sample for new groups")

    def test_every_sample_matches_its_action(self):
        for group, (phrase, expected) in DOCUMENTED.items():
            self.assertEqual(sc._match_phrase(phrase), expected, group)

    def test_clear_queue_phrasings(self):
        for phrase in ("clear queue", "clear the queue", "empty the queue"):
            self.assertEqual(sc._match_phrase(phrase), "clearqueue", phrase)

    def test_replay_is_documented_and_works(self):
        playback = dict(sc.COMMAND_HELP)["playback"]
        self.assertIn("replay", playback)
        self.assertIn("play last", playback)
        self.assertEqual(sc._match_phrase("replay"), "replay")
        self.assertEqual(sc._match_phrase("play last"), "replay")


class SeekTests(unittest.TestCase):
    """The seek arithmetic, without Spotify."""

    class FakeSession:
        def __init__(self, progress):
            self.progress = progress
            self.calls = []

        def request(self, method, path, **kw):
            self.calls.append((method, path, kw))
            if method == "GET":
                return {"progress_ms": self.progress}
            if path == "/me/player/seek":
                self.progress = kw["params"]["position_ms"]   # the read-back agrees
            return {}

    @staticmethod
    def seek_call(session):
        """The seek write itself (the confirmation GETs come after it)."""
        return next(c for c in session.calls
                    if c[0] == "PUT" and c[1] == "/me/player/seek")

    def test_offset_moves_relative_to_the_position(self):
        s = self.FakeSession(60_000)
        self.assertEqual(sc._seek(s, 30_000), f"at 1:30 {sc.CONFIRMED_MARK}")
        self.assertEqual(self.seek_call(s)[2]["params"]["position_ms"], 90_000)
        s = self.FakeSession(5_000)
        sc._seek(s, -15_000)
        self.assertEqual(self.seek_call(s)[2]["params"]["position_ms"], 0)

    def test_zero_restarts_the_track(self):
        # restart / start over arrive as seek:0 - a delta of 0 used to leave the
        # track exactly where it was
        s = self.FakeSession(120_000)
        sc._seek(s, 0)
        self.assertEqual(self.seek_call(s)[2]["params"]["position_ms"], 0)

    def test_do_replay_seeks_to_zero(self):
        s = self.FakeSession(120_000)
        message = sc._do("replay", s)
        self.assertEqual(self.seek_call(s)[2]["params"], {"position_ms": 0})
        self.assertIn("from the start", message)
        self.assertTrue(message.endswith(sc.CONFIRMED_MARK), message)


class LibraryTests(unittest.TestCase):
    """These need the cached library snapshot; they skip without it."""

    @classmethod
    def setUpClass(cls):
        cls.tracks = sc._collection_tracks()

    def require_library(self):
        if not self.tracks:
            self.skipTest("no snapshots/collection.json")

    def test_misheard_title_falls_back_to_the_real_one(self):
        # Data-driven: the misheard title is built from a real snapshot entry
        # (one letter dropped, the way STT hears it), so no song name is
        # hard-coded here.
        self.require_library()
        for row in self.tracks.values():
            title = str(row.get("title") or "").strip()
            words = title.split()
            if not (2 <= len(words) <= 6) or not (10 <= len(title) <= 40):
                continue
            victim = max(words, key=len)
            if len(victim) < 5:
                continue
            misheard = title.replace(victim, victim[:-1], 1)
            if misheard == title:
                continue
            found = sc._collection_lookup(misheard, fuzzy=True)
            if found and sc._norm(victim[:-1]) in sc._norm(found[1]):
                return                     # the near miss resolved to the real song
        self.fail("no library title survived a one-letter mishearing")

    def test_nonsense_matches_nothing(self):
        self.require_library()
        self.assertIsNone(sc._collection_lookup("[no such song]", fuzzy=True))

    def test_mix_fills_to_the_requested_size(self):
        self.require_library()
        seed = next((str(row.get("title") or "").strip()
                     for row in self.tracks.values() if row.get("title")), "")
        self.assertTrue(seed, "the snapshot has at least one title")
        title, uris = sc.mix_candidates(seed, 15)
        self.assertTrue(title)
        self.assertEqual(len(uris), 15)
        self.assertEqual(len(set(uris)), 15)
        keys = [sc._song_key(self.tracks.get(uri, {})) for uri in uris]
        self.assertEqual(len(set(keys)), len(keys),
                         "the same song appeared twice in a mix")


class UpdateTests(unittest.TestCase):
    """Settings > Auto-update: version check + install that keeps every user file."""

    def test_version_comparison(self):
        self.assertTrue(sc.is_newer_version("1.0.1", "1.0.0"))
        self.assertTrue(sc.is_newer_version("v2.0", "1.9.9"))
        self.assertTrue(sc.is_newer_version("1.10.0", "1.9.9"))
        self.assertFalse(sc.is_newer_version("1.0.0", "1.0.0"))
        self.assertFalse(sc.is_newer_version("1.0.0", "1.0.1"))
        self.assertFalse(sc.is_newer_version("", "1.0.0"))
        self.assertFalse(sc.is_newer_version("garbage", "1.0.0"))

    def test_local_version_is_read_from_the_version_file(self):
        self.assertRegex(sc.app_version(), r"^\d+\.\d+")

    def test_a_github_token_is_only_sent_when_configured(self):
        self.assertNotIn("Authorization", sc._update_headers())
        self.assertEqual(sc._update_headers("tok").get("Authorization"), "Bearer tok")

    def test_certificate_failure_falls_back_to_curl_with_the_token_on_stdin(self):
        import ssl as _ssl
        seen = {}
        old_open, old_run = sc.urllib.request.urlopen, sc.subprocess.run

        def refuse(*_a, **_k):
            raise sc.urllib.error.URLError(
                _ssl.SSLCertVerificationError(1, "certificate verify failed: CERTIFICATE_VERIFY_FAILED"))

        class _Done:
            returncode = 0
            stdout = b"PK-update-bytes"
            stderr = b""

        def fake_run(cmd, **kw):
            seen["cmd"], seen["input"] = cmd, kw.get("input", b"")
            return _Done()

        sc.urllib.request.urlopen, sc.subprocess.run = refuse, fake_run
        try:
            data = sc._http_get("https://example.invalid/VERSION",
                                {"User-Agent": "curator-updater/1.0", "Authorization": "Bearer tok"}, 5)
        finally:
            sc.urllib.request.urlopen, sc.subprocess.run = old_open, old_run
        self.assertEqual(data, b"PK-update-bytes")
        self.assertEqual(seen["cmd"][0], "curl.exe")
        self.assertIn(b"Authorization: Bearer tok", seen["input"])
        self.assertNotIn("tok", " ".join(seen["cmd"]), "the token never goes on the command line")

    def test_protected_user_files_are_never_updated(self):
        for rel in ("curator/config.json", "curator/.curator_token.json",
                    "curator/appearance.json", "curator/snapshots/collection.json",
                    "curator/backups/code.zip",
                    "AGENT_NOTES.md", "../outside.txt",
                    "curator/../evil.py", "C:/Windows/evil.py", "other/config.json",
                    "other/my_token.json"):
            self.assertFalse(sc.update_allows(rel), rel)
        for rel in ("VERSION", "curator/curator.py", "curator/curator_gui.py",
                    "SETUP.md", "curator/branding/curator.ico"):
            self.assertTrue(sc.update_allows(rel), rel)

    def test_apply_update_zip_writes_code_and_keeps_user_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "curator" / "snapshots").mkdir(parents=True)
            (root / "curator" / "config.json").write_text('{"mine": 1}', encoding="utf-8")
            (root / "curator" / "appearance.json").write_text('{"accent": "#a855f7"}', encoding="utf-8")
            (root / "curator" / "snapshots" / "plays.jsonl").write_text("play\n", encoding="utf-8")
            (root / "curator" / "curator.py").write_text("old code", encoding="utf-8")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as bundle:
                bundle.writestr("Curator-main/VERSION", "1.2.3\n")
                bundle.writestr("Curator-main/curator/curator.py", "new code")
                bundle.writestr("Curator-main/curator/config.json", "OVERWRITTEN")
                bundle.writestr("Curator-main/curator/appearance.json", "OVERWRITTEN")
                bundle.writestr("Curator-main/curator/snapshots/plays.jsonl", "OVERWRITTEN")
                bundle.writestr("Curator-main/curator/backups/mine.json", "OVERWRITTEN")
            changed = sc.apply_update_zip(buf.getvalue(), root=root)
            self.assertEqual((root / "curator" / "curator.py").read_text(encoding="utf-8"), "new code")
            self.assertEqual((root / "VERSION").read_text(encoding="utf-8").strip(), "1.2.3")
            self.assertEqual((root / "curator" / "config.json").read_text(encoding="utf-8"), '{"mine": 1}')
            self.assertEqual((root / "curator" / "appearance.json").read_text(encoding="utf-8"),
                             '{"accent": "#a855f7"}')
            self.assertEqual((root / "curator" / "snapshots" / "plays.jsonl").read_text(encoding="utf-8"),
                             "play\n")
            self.assertFalse((root / "curator" / "backups" / "mine.json").exists(),
                             "your own backup files are never written by an update")
            self.assertIn("curator/curator.py", changed)
            self.assertNotIn("curator/config.json", changed)

    def test_garbage_archive_is_refused(self):
        with self.assertRaises(sc.PlanError):
            sc.apply_update_zip(b"not a zip", root=Path(tempfile.gettempdir()))


class TokenAtRestTests(unittest.TestCase):
    """The login token is encrypted at rest (Windows DPAPI) and still loads."""

    GOOD = {"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self._old = (sc.TOKEN_PATH, sc.LEGACY_TOKEN_PATH)
        sc.TOKEN_PATH = tmp / ".curator_token.json"
        sc.LEGACY_TOKEN_PATH = tmp / ".spotify_token.json"

    def tearDown(self):
        sc.TOKEN_PATH, sc.LEGACY_TOKEN_PATH = self._old
        self._tmp.cleanup()

    def test_saved_token_is_sealed_and_round_trips(self):
        sc.save_token(self.GOOD)
        on_disk = sc.TOKEN_PATH.read_text(encoding="utf-8")
        self.assertNotIn("refresh_token", on_disk, "the refresh token must not sit in plain text")
        if os.name == "nt":
            self.assertIn("dpapi", json.loads(on_disk))
        self.assertEqual(sc.load_token(), self.GOOD)

    def test_plaintext_token_from_an_old_build_is_sealed_on_first_read(self):
        sc.TOKEN_PATH.write_text(json.dumps(self.GOOD), encoding="utf-8")
        self.assertEqual(sc.load_token(), self.GOOD)       # an older file still works
        if os.name == "nt" and sc._dpapi_seal(True, b"x") is not None:
            self.assertNotIn("refresh_token", sc.TOKEN_PATH.read_text(encoding="utf-8"))
            self.assertEqual(sc.load_token(), self.GOOD)   # the sealed copy loads too

    def test_a_sealed_token_that_cannot_be_opened_asks_for_a_new_login(self):
        if os.name != "nt" or sc._dpapi_seal(True, b"x") is None:
            self.skipTest("DPAPI is Windows-only")
        sc.TOKEN_PATH.write_text(json.dumps({"dpapi": "bm90LWEtcmVhbC1ibG9i"}),
                                 encoding="utf-8")
        with self.assertRaises(sc.AuthError):
            sc.load_token()


class DisconnectAndEraseTests(unittest.TestCase):
    """logout deletes the token; erase deletes every file Curator stored."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._root = Path(self._tmp.name)
        self._old = (sc.HERE, sc.TOKEN_PATH, sc.LEGACY_TOKEN_PATH, sc.BACKUP_DIR,
                     sc.CONFIG_PATH)
        sc.HERE = self._root
        sc.TOKEN_PATH = self._root / ".curator_token.json"
        sc.LEGACY_TOKEN_PATH = self._root / ".spotify_token.json"
        sc.BACKUP_DIR = self._root / "backups"
        sc.CONFIG_PATH = self._root / "config.json"
        (self._root / "snapshots").mkdir()
        (self._root / "snapshots" / "plays.jsonl").write_text("{}\n", encoding="utf-8")
        sc.BACKUP_DIR.mkdir()
        (sc.BACKUP_DIR / "b.json").write_text("{}", encoding="utf-8")
        sc.TOKEN_PATH.write_text("{}", encoding="utf-8")
        sc.CONFIG_PATH.write_text('{"client_id": "x"}', encoding="utf-8")
        (self._root / "appearance.json").write_text("{}", encoding="utf-8")

    def tearDown(self):
        (sc.HERE, sc.TOKEN_PATH, sc.LEGACY_TOKEN_PATH, sc.BACKUP_DIR,
         sc.CONFIG_PATH) = self._old
        self._tmp.cleanup()

    def test_logout_deletes_the_stored_token(self):
        self.assertEqual(sc.main(["logout"]), 0)
        self.assertFalse(sc.TOKEN_PATH.exists())
        self.assertTrue((self._root / "snapshots" / "plays.jsonl").exists(),
                        "logout keeps local data")

    def test_erase_removes_token_logs_and_backups_but_keeps_settings(self):
        self.assertEqual(sc.main(["erase", "--yes"]), 0)
        self.assertFalse(sc.TOKEN_PATH.exists())
        self.assertFalse((self._root / "snapshots").exists())
        self.assertFalse(sc.BACKUP_DIR.exists())
        self.assertTrue(sc.CONFIG_PATH.exists())
        self.assertTrue((self._root / "appearance.json").exists())

    def test_erase_all_also_removes_the_settings(self):
        self.assertEqual(sc.main(["erase", "--all", "--yes"]), 0)
        self.assertFalse(sc.CONFIG_PATH.exists())
        self.assertFalse((self._root / "appearance.json").exists())

    def test_erase_never_deletes_when_nobody_can_answer(self):
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")       # not a tty: _confirm returns False
        try:
            self.assertEqual(sc.main(["erase"]), 0)
        finally:
            sys.stdin = old_stdin
        self.assertTrue(sc.TOKEN_PATH.exists())
        self.assertTrue((self._root / "snapshots").exists())


class SpotifyLinkBackTests(unittest.TestCase):
    def test_spotify_uris_map_to_open_spotify_links(self):
        self.assertEqual(sc.spotify_web_url("spotify:track:abc123"),
                         "https://open.spotify.com/track/abc123")
        self.assertEqual(sc.spotify_web_url("spotify:playlist:xyz"),
                         "https://open.spotify.com/playlist/xyz")
        for uri in ("", "spotify:local:a:b:1", "spotify:track:",
                    "https://open.spotify.com/track/x", "spotify:user:1"):
            self.assertEqual(sc.spotify_web_url(uri), "", uri)


class LibraryCacheTests(unittest.TestCase):
    """The library index is a cache: existing snapshots refresh after 14 days."""

    def test_missing_cache_is_not_stale_and_old_cache_is(self):
        with tempfile.TemporaryDirectory() as folder:
            old_path = sc.library_cache_path
            sc.library_cache_path = lambda: Path(folder) / "collection.json"
            try:
                self.assertFalse(sc.library_cache_stale())
                path = sc.library_cache_path()
                path.write_text("{}", encoding="utf-8")
                self.assertFalse(sc.library_cache_stale())
                old = time.time() - (sc.LIBRARY_MAX_AGE_DAYS + 1) * 86400
                os.utime(path, (old, old))
                self.assertTrue(sc.library_cache_stale())
            finally:
                sc.library_cache_path = old_path

    def test_backup_prunes_archives_older_than_30_days(self):
        with tempfile.TemporaryDirectory() as folder:
            old_dir = sc.BACKUP_DIR
            sc.BACKUP_DIR = Path(folder)
            try:
                old = sc.BACKUP_DIR / "code-old.zip"
                fresh = sc.BACKUP_DIR / "code-fresh.zip"
                for path in (old, fresh):
                    path.write_bytes(b"x")
                stamp = time.time() - (sc.BACKUP_KEEP_DAYS + 1) * 86400
                os.utime(old, (stamp, stamp))
                sc.cmd_backup(type("Args", (), {"note": "test"})())
                self.assertFalse(old.exists())
                self.assertTrue(fresh.exists())
            finally:
                sc.BACKUP_DIR = old_dir


if __name__ == "__main__":
    unittest.main(verbosity=2)
