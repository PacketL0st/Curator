import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import curator as sc  # noqa: E402


class PhraseTests(unittest.TestCase):
    """The matcher is where every voice regression has come from: pin it down."""

    CASES = {
        # plain transport
        "next": "next",
        "skip": "next",
        "skip it": "next",
        "skip this": "next",
        "skip this song": "next",
        "skip to next": "next",
        "next song": "next",
        "next track": "next",
        "can you skip": "next",
        "previous": "prev",
        "back": "prev",
        "pause": "pause",
        # "stop" pauses the song like "pause"; the microphone is "stop listening"
        # only, and the longer "stop listening" wins over the "stop" inside it.
        "stop": "pause",
        "stop it": "pause",
        "stop playing": "pause",
        "stop the song": "pause",
        "stop music": "pause",
        "stop the music": "pause",
        "stop playback": "pause",
        "stop listening now": "quit",
        "play stop": "play:stop",
        "play": "play",
        "resume": "play",
        # volume / likes / shuffle / repeat
        "louder": "volup",
        "quieter": "voldown",
        "like this": "like",
        "unlike this": "unlike",
        "shuffle on": "shuffleon",
        "shuffle off": "shuffleoff",
        "repeat on": "repeat:on",
        "repeat off": "repeat:off",
        "repeat song": "repeat:track",
        "mute": "mute:1",
        "unmute": "mute:0",
        # numbers
        "volume 50": "volset:50",
        "volume 0": "volset:0",
        "turn it volume 50": "volset:50",
        "skip ahead": "seek:+30",
        "skip ahead 45": "seek:+45",
        "go back": "seek:-15",
        "go back 10": "seek:-10",
        "rewind 20": "seek:-20",
        "restart": "seek:0",
        # arguments
        "queue [song]": "queue:[song]",
        "queue song [song]": "queue:[song]",
        "play [song]": "play:[song]",
        "play song [song]": "song:[song]",
        "play album [album]": "album:[album]",
        "play artist [artist]": "artist:[artist]",
        "queue [song] by [artist]": "queue:[song] by [artist]",
        # whole-string scanning with garbage prefixes
        "ququeue iqueue [song] by [artist]": "queue:[song] by [artist]",
        "um queue [song]": "queue:[song]",
        "okay next": "next",
        "hey play song [song]": "song:[song]",
        "can you play album [album]": "album:[album]",
        # info / app
        "what is playing": "player",
        "what is playing right now": "player",
        "system command": "help",
        "close": "close",
        "exit": "close",
        "stop listening": "quit",
    }

    def test_cases(self):
        for phrase, expected in self.CASES.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(sc._match_phrase(phrase), expected)

    def test_no_match(self):
        for phrase in ("", "   ", "the merits last", "blah blah", "skipping", "skipped"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(sc._match_phrase(phrase))

    def test_playing_does_not_match_play(self):
        # "play" must not be found inside "playing"
        self.assertEqual(sc._match_phrase("what is playing"), "player")

    def test_bare_queue_has_no_argument(self):
        self.assertIsNone(sc._match_phrase("queue"))


class SkipQueuedTests(unittest.TestCase):
    class Fake:
        def __init__(self, playing):
            self.playing = playing
            self.calls = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path))
            if path == "/me/player":
                return {"item": {"uri": self.playing}} if self.playing else {}
            return {}

    def setUp(self):
        sc._LAST_QUEUED.update({"uri": "spotify:track:SEED", "label": "Solo — Test"})

    def test_refuses_when_not_playing(self):
        fake = self.Fake("spotify:track:OTHER")
        with self.assertRaises(sc.PlanError):
            sc._skip_queued(fake)
        self.assertEqual(fake.calls, [("GET", "/me/player")])  # no skip issued

    def test_skips_when_playing(self):
        fake = self.Fake("spotify:track:SEED")
        self.assertIn("skipped", sc._skip_queued(fake))
        self.assertIn(("POST", "/me/player/next"), fake.calls)

    def test_refuses_when_nothing_queued(self):
        sc._LAST_QUEUED.update({"uri": None, "label": None})
        with self.assertRaises(sc.PlanError):
            sc._skip_queued(self.Fake(None))


class UnqueueTests(unittest.TestCase):
    """Undoing a queue command: skip what plays now, flag what still waits."""

    class Fake:
        def __init__(self, current=None, queue=()):
            self.current = current
            self.queue = list(queue)
            self.calls = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params))
            if path == "/me/player":
                return {"item": {"uri": self.current}} if self.current else {}
            if path == "/me/player/queue":
                return {"queue": [{"uri": uri} for uri in self.queue]}
            return {}

    def test_skips_a_track_that_is_playing_now(self):
        fake = self.Fake("spotify:track:queued")
        skipped, pending = sc.unqueue_tracks(fake, ["spotify:track:queued"])
        self.assertEqual(skipped, ["spotify:track:queued"])
        self.assertEqual(pending, [])
        self.assertIn(("POST", "/me/player/next", None), fake.calls)

    def test_marks_a_track_still_waiting_in_the_queue(self):
        fake = self.Fake("spotify:track:now", ["spotify:track:a", "spotify:track:b"])
        skipped, pending = sc.unqueue_tracks(fake, ["spotify:track:b"])
        self.assertEqual(skipped, [])
        self.assertEqual(pending, ["spotify:track:b"])
        self.assertNotIn(("POST", "/me/player/next", None), fake.calls)

    def test_a_track_already_gone_is_neither_skipped_nor_marked(self):
        fake = self.Fake("spotify:track:now", ["spotify:track:a"])
        self.assertEqual(sc.unqueue_tracks(fake, ["spotify:track:gone"]), ([], []))
        self.assertEqual(sc.unqueue_tracks(fake, []), ([], []))

    def test_queue_uris_remembers_the_batch_for_undo(self):
        fake = self.Fake()
        old = list(sc._LAST_QUEUED.get("batch") or [])
        try:
            added = sc._queue_uris(fake, ["spotify:track:a", "spotify:track:b"])
            self.assertEqual(added, ["spotify:track:a", "spotify:track:b"])
            self.assertEqual(sc._LAST_QUEUED["batch"], ["spotify:track:a", "spotify:track:b"])
        finally:
            sc._LAST_QUEUED["batch"] = old


class MixDedupeTests(unittest.TestCase):
    """mix_candidates: one song per mix - copies collapse, the seed never returns."""

    def setUp(self):
        def rec(title, artist, ms):
            return {"title": title, "artists": [artist], "duration_ms": ms}

        self.tracks = {
            "spotify:track:seed": rec("Seed Song", "Zed Seed", 200000),
            "spotify:track:seed2": rec("Seed Song", "Zed Seed", 205000),   # re-release
            "spotify:track:a1": rec("Alpha", "Zed Seed", 180000),        # album cut
            "spotify:track:a2": rec("Alpha", "Zed Seed", 181500),        # single copy
            "spotify:track:a3": rec("Alpha", "Zed Seed", 196000),        # deluxe copy
            "spotify:track:b1": rec("Beta", "Zed Seed", 170000),
            "spotify:track:c1": rec("Gamma", "Zed Seed", 160000),
            "spotify:track:d1": rec("Delta", "Zed Seed", 150000),
            "spotify:track:remix": rec("Alpha (Remix)", "Zed Seed", 210000),
            "spotify:track:other": rec("Alpha", "Other Artist", 180000),
        }
        self._saved = (sc._collection_tracks, sc._collection_lookup, sc._read_log,
                       dict(sc._COLLECTION["liked"]), dict(sc._COLLECTION["rank"]))
        sc._collection_tracks = lambda: self.tracks
        sc._collection_lookup = lambda text, fuzzy=False: ("spotify:track:seed", "Seed Song")
        sc._read_log = lambda path: []
        sc._COLLECTION["liked"] = {"spotify:track:a2": True}
        sc._COLLECTION["rank"] = {}

    def tearDown(self):
        (sc._collection_tracks, sc._collection_lookup, sc._read_log,
         liked, rank) = self._saved
        sc._COLLECTION["liked"] = liked
        sc._COLLECTION["rank"] = rank

    def test_no_song_appears_twice_in_a_mix(self):
        title, uris = sc.mix_candidates("seed", 20)
        self.assertEqual(title, "Seed Song")
        self.assertEqual(len(set(uris)), len(uris), "a URI was reused")
        keys = [sc._song_key(self.tracks[u]) for u in uris]
        self.assertEqual(len(set(keys)), len(keys), "the same song was used twice")
        # three copies of "Alpha" collapse to the liked one, never two of them
        self.assertIn("spotify:track:a2", uris)
        self.assertNotIn("spotify:track:a1", uris)
        self.assertNotIn("spotify:track:a3", uris)
        # the seed song does not come back through another copy of itself
        self.assertNotIn("spotify:track:seed", uris)
        self.assertNotIn("spotify:track:seed2", uris)
        # a remix (its own title) and another artist's "Alpha" are own songs
        self.assertIn("spotify:track:remix", uris)
        self.assertIn("spotify:track:other", uris)

    def test_a_thin_library_gives_a_shorter_mix_not_a_repeat(self):
        # 6 distinct songs exist (Alpha, Alpha (Remix), Beta, Gamma, Delta and the
        # other artist's Alpha); asking for 20 stops at 6 rather than repeating.
        _title, uris = sc.mix_candidates("seed", 20)
        self.assertEqual(len(uris), 6)
        _title, smaller = sc.mix_candidates("seed", 2)
        self.assertEqual(len(smaller), 2)
        self.assertEqual(smaller[0], "spotify:track:a2", "the liked copy is the one kept")

    def test_same_song_ignores_length_but_not_artist_or_title(self):
        alpha = {"title": "Alpha", "artists": ["Zed Seed"], "duration_ms": 180000}
        self.assertTrue(sc._same_song(
            alpha, {"title": "alpha!", "artists": ["zed seed"], "duration_ms": 196000}),
            "same title + artist across releases, lengths a few seconds apart")
        self.assertFalse(sc._same_song(
            alpha, {"title": "Alpha", "artists": ["Other Artist"], "duration_ms": 180000}))
        self.assertFalse(sc._same_song(
            alpha, {"title": "Alpha (Remix)", "artists": ["Zed Seed"], "duration_ms": 180000}))
        blank = {"title": "", "artists": ["Zed Seed"], "duration_ms": 1000}
        self.assertFalse(sc._same_song(blank, dict(blank)), "an empty title is never a match")


class OfflineTests(unittest.TestCase):
    """No internet: requests fail fast and clearly, updates never install."""

    def setUp(self):
        self._urlopen = sc.urllib.request.urlopen
        self._send = sc.Session._send

        def offline(*_a, **_k):
            raise sc.urllib.error.URLError(
                socket.gaierror(11001, "getaddrinfo failed"))

        def offline_send(*_a, **_k):
            raise socket.gaierror(11001, "getaddrinfo failed")

        sc.urllib.request.urlopen = offline
        sc.Session._send = offline_send

    def tearDown(self):
        sc.urllib.request.urlopen = self._urlopen
        sc.Session._send = self._send

    @staticmethod
    def session(expired=False):
        expires = time.time() - 60 if expired else time.time() + 3600
        return sc.Session({"client_id": "x"},
                          {"access_token": "t", "refresh_token": "r",
                           "expires_at": expires})

    def test_dns_failure_fails_at_once_with_a_network_error(self):
        started = time.monotonic()
        with self.assertRaises(sc.SpotifyError) as caught:
            self.session().request("GET", "/me/player")
        self.assertLess(time.monotonic() - started, 1.0, "no retry delay offline")
        self.assertIn("Network error talking to Spotify", str(caught.exception))

    def test_expired_token_offline_reports_spotify_unreachable(self):
        with self.assertRaises(sc.SpotifyError) as caught:
            self.session(expired=True).request("GET", "/me/player")
        self.assertIn("Could not reach Spotify", str(caught.exception))

    def test_update_check_offline_raises_and_installs_nothing(self):
        with self.assertRaises(OSError):
            sc.check_for_update()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "VERSION").write_text("0.0.1", encoding="utf-8")
            with self.assertRaises(OSError):
                sc.apply_update(root=root)
            self.assertEqual([p.name for p in root.rglob("*")], ["VERSION"],
                             "a failed update must write nothing")


class AlbumCacheCase(unittest.TestCase):
    """Keep the track -> album cache out of the user's snapshots folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._saved = (sc.ALBUM_CACHE_FILE, dict(sc._ALBUM_CACHE), sc._ALBUM_CACHE_LOADED)
        sc.ALBUM_CACHE_FILE = Path(self._tmp.name) / "album-context.json"
        sc._ALBUM_CACHE.clear()
        sc._ALBUM_CACHE_LOADED = True

    def tearDown(self):
        sc.ALBUM_CACHE_FILE, cache, loaded = self._saved
        sc._ALBUM_CACHE.clear()
        sc._ALBUM_CACHE.update(cache)
        sc._ALBUM_CACHE_LOADED = loaded
        self._tmp.cleanup()


class PlayResumeTests(AlbumCacheCase):
    """`play`: Spotify's own resume first; start tracks only when nothing resumes."""

    class PausedOnPlaylist:
        """Paused mid-context: the plain resume is all that is needed."""

        def __init__(self):
            self.calls = []
            self.playing = False

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if method == "PUT" and path == "/me/player/play":
                self.playing = True
            if method == "GET" and path == "/me/player":
                return {"is_playing": self.playing,
                        "item": {"uri": "spotify:track:cur"},
                        "context": {"uri": "spotify:playlist:p1"}, "progress_ms": 1000}
            return {}

    class IdleNoDevice:
        """Nothing playing and no active device; waking one resumes a context."""

        def __init__(self):
            self.calls = []
            self.playing = False

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if path == "/me/player/play":
                if params is None:
                    raise sc.SpotifyError("Player command failed: No active device found", 404)
                self.playing = True
                return {}
            if path == "/me/player/devices":
                return {"devices": [{"id": "dev1", "type": "Computer"}]}
            if method == "GET" and path == "/me/player":
                if self.playing:
                    return {"is_playing": True, "item": {"uri": "spotify:track:cur"},
                            "context": {"uri": "spotify:playlist:p1"}}
                return {}
            return {}

    class IdleDead:
        """Nothing playing and a plain resume starts nothing at all."""

        def __init__(self):
            self.calls = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if method == "GET" and path == "/me":
                return {"id": "u1"}
            return {}

    def test_play_resumes_normally(self):
        fake = self.PausedOnPlaylist()
        self.assertEqual(sc._do("play", fake), "play ✓")
        writes = [call[:2] for call in fake.calls if call[0] != "GET"]
        self.assertEqual(writes, [("PUT", "/me/player/play")])
        self.assertFalse(any(call[3] for call in fake.calls), "a resume sends no body")

    def test_play_wakes_a_device_when_none_is_active(self):
        fake = self.IdleNoDevice()
        self.assertEqual(sc._do("play", fake), "play ✓")
        plays = [c for c in fake.calls if c[1] == "/me/player/play"]
        self.assertEqual(plays[-1][2], {"device_id": "dev1"})
        self.assertFalse(any(c[1] == "/me" for c in fake.calls),
                         "a resume that worked must not start liked songs")

    def test_play_starts_liked_songs_when_nothing_resumes(self):
        fake = self.IdleDead()
        with mock.patch.object(sc, "_is_playing", return_value=False):
            result = sc._do("play", fake)
        self.assertIn("liked songs", result)
        self.assertTrue(result.endswith(sc.UNCONFIRMED_MARK), result)
        plays = [c for c in fake.calls if c[1] == "/me/player/play"]
        self.assertEqual(plays[-1][3], {"context_uri": "spotify:user:u1:collection"})

    def test_play_resumes_a_contextless_track_inside_its_album(self):
        # left over from a bare single-track play: nothing follows it, so resume
        # inside its album context at the same position instead
        class Contextless:
            def __init__(self):
                self.calls = []
                self.playing = False

            def request(self, method, path, params=None, body=None, _retry_auth=True):
                self.calls.append((method, path, params, body))
                if method == "PUT" and path == "/me/player/play":
                    self.playing = True
                if method == "GET" and path == "/me/player":
                    return {"is_playing": self.playing,
                            "item": {"uri": "spotify:track:T1"},
                            "context": None, "progress_ms": 42000}
                if path == "/tracks/T1":
                    return {"album": {"uri": "spotify:album:A1"}, "track_number": 3}
                return {}

        fake = Contextless()
        self.assertEqual(sc._do("play", fake), "play ✓")
        plays = [c for c in fake.calls if c[1] == "/me/player/play"]
        self.assertEqual(plays[-1][3], {"context_uri": "spotify:album:A1",
                                       "offset": {"uri": "spotify:track:T1"},
                                       "position_ms": 42000})


class TrackPlaybackTests(AlbumCacheCase):
    """A single track plays inside its ALBUM context, never as a bare uri list.

    The desktop client ignores `{"uris": [one track]}` (204, nothing plays, the
    current playback stops). `context_uri` + offset plays it and keeps a real
    context, so Spotify carries on after the track instead of running out.
    """

    class Fake:
        def __init__(self, *, playing=False, album="spotify:album:A1", number=3,
                     search_items=None, fail_offset_uri=False, fail_track=None):
            self.calls = []
            self.playing = playing
            self.album = album
            self.number = number
            self.search_items = search_items or []
            self.fail_offset_uri = fail_offset_uri
            self.fail_track = fail_track
            self.queue = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if path.startswith("/tracks/"):
                if self.fail_track:
                    raise sc.SpotifyError("Forbidden", self.fail_track)
                return {"album": {"uri": self.album}, "track_number": self.number}
            if method == "GET" and path == "/me/player":
                if self.playing:
                    return {"is_playing": True, "item": {"uri": "spotify:track:cur"},
                            "context": {"uri": "spotify:playlist:p1"}}
                return {}
            if method == "GET" and path == "/search":
                return {"tracks": {"items": self.search_items}}
            if method == "PUT" and path == "/me/player/play":
                if self.fail_offset_uri and (body or {}).get("offset", {}).get("uri"):
                    raise sc.SpotifyError("Invalid offset", 400)
                self.playing = True          # Spotify starts playing (read-back sees it)
                return {}
            if method == "POST" and path == "/me/player/queue":
                self.queue.append((params or {}).get("uri"))
                return {}
            if method == "GET" and path == "/me/player/queue":
                return {"queue": [{"uri": uri} for uri in self.queue]}
            return {}

        def plays(self):
            return [c[3] for c in self.calls if c[1] == "/me/player/play"]

        def queued(self):
            return [c[2]["uri"] for c in self.calls
                    if c[0] == "POST" and c[1] == "/me/player/queue"]

    TRACK = "spotify:track:T1"

    def test_one_track_plays_inside_its_album_context(self):
        fake = self.Fake()
        sc._play_one_track(fake, self.TRACK)
        self.assertEqual(fake.plays(), [{"context_uri": "spotify:album:A1",
                                         "offset": {"uri": self.TRACK}}])
        self.assertEqual([c[1] for c in fake.calls if c[1].startswith("/tracks/")],
                         ["/tracks/T1"])

    def test_the_album_lookup_is_cached_per_track(self):
        fake = self.Fake()
        sc._play_one_track(fake, self.TRACK)
        sc._play_one_track(fake, self.TRACK)
        lookups = [c for c in fake.calls if c[1].startswith("/tracks/")]
        self.assertEqual(len(lookups), 1, "one GET /tracks/{id} per song, ever")

    def test_search_hint_skips_the_lookup(self):
        fake = self.Fake(album="spotify:album:B2")
        body = sc.track_play_body(fake, "spotify:track:T9", "spotify:album:B2", 4)
        self.assertEqual(body, {"context_uri": "spotify:album:B2",
                                "offset": {"uri": "spotify:track:T9"}})
        self.assertEqual(fake.calls, [])

    def test_refused_offset_falls_back_to_the_track_number(self):
        fake = self.Fake(fail_offset_uri=True, number=3)
        sc._play_one_track(fake, self.TRACK)
        self.assertEqual(fake.plays(), [
            {"context_uri": "spotify:album:A1", "offset": {"uri": self.TRACK}},
            {"context_uri": "spotify:album:A1", "offset": {"position": 2}},
        ])

    def test_unknown_album_falls_back_to_the_plain_uri_request(self):
        fake = self.Fake(fail_track=403)
        sc._play_one_track(fake, self.TRACK)
        self.assertEqual(fake.plays(), [{"uris": [self.TRACK]}])

    @staticmethod
    def search_item(uri="spotify:track:T1", album_uri="spotify:album:A1"):
        return {"uri": uri, "id": uri.rsplit(":", 1)[-1], "name": "Worth It",
                "artists": [{"name": "Corbin"}], "duration_ms": 200000,
                "track_number": 2, "album": {"name": "Album", "uri": album_uri}}

    def test_queue_song_while_playing_queues_after_the_current_song(self):
        fake = self.Fake(playing=True, search_items=[self.search_item()])
        result = sc._queue_song(fake, "worth it")
        self.assertTrue(result.startswith("queued "), result)
        self.assertEqual(fake.queued(), ["spotify:track:T1"])
        self.assertEqual(fake.plays(), [], "queueing must not restart playback")

    def test_queue_song_when_idle_starts_it_in_its_album_instead(self):
        fake = self.Fake(playing=False, search_items=[self.search_item()])
        result = sc._queue_song(fake, "worth it")
        self.assertTrue(result.startswith("nothing was playing - started"), result)
        self.assertEqual(fake.plays(), [{"context_uri": "spotify:album:A1",
                                         "offset": {"uri": "spotify:track:T1"}}])
        self.assertEqual(fake.queued(), [], "nothing to queue into while idle")

    def test_start_or_queue_when_idle_starts_the_first_and_queues_the_rest(self):
        fake = self.Fake(playing=False)
        started = sc._start_or_queue(fake, ["spotify:track:T1", "spotify:track:T2"])
        self.assertEqual(started, "spotify:track:T1")
        self.assertEqual(fake.queued(), ["spotify:track:T2"])
        self.assertEqual(fake.plays()[0]["offset"], {"uri": "spotify:track:T1"})
        self.assertEqual(sc._LAST_QUEUED["batch"], ["spotify:track:T1", "spotify:track:T2"])

    def test_start_or_queue_while_playing_queues_everything(self):
        fake = self.Fake(playing=True)
        started = sc._start_or_queue(fake, ["spotify:track:T1", "spotify:track:T2"])
        self.assertIsNone(started)
        self.assertEqual(fake.queued(), ["spotify:track:T1", "spotify:track:T2"])
        self.assertEqual(fake.plays(), [])


class VolumeTests(unittest.TestCase):
    class Fake:
        def __init__(self, echoes=True):
            self.sent = None
            self.volume = None
            self.echoes = echoes           # False: Spotify never reflects the write

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            if method == "PUT" and path == "/me/player/volume":
                self.sent = params
                self.volume = params["volume_percent"]
                return {}
            if method == "GET" and path == "/me/player":
                seen = self.volume if self.echoes else 37
                return {"device": {"volume_percent": seen}}
            return {}

    def test_clamps(self):
        for target, expected in ((50, 50), (150, 100), (-20, 0), (0, 0), (100, 100)):
            fake = self.Fake()
            result = sc._set_volume(fake, target)
            self.assertEqual(fake.sent["volume_percent"], expected, target)
            self.assertEqual(result, f"volume {expected}% {sc.CONFIRMED_MARK}")

    def test_unconfirmed_volume_gets_the_cross(self):
        fake = self.Fake(echoes=False)
        with mock.patch.object(sc, "VERIFY_DELAY", 0):
            result = sc._set_volume(fake, 50)
        self.assertEqual(result, f"volume 50% {sc.UNCONFIRMED_MARK}")


class ConfirmationTests(unittest.TestCase):
    """Write actions are read back from Spotify and marked ✓ / ✗ on the result line."""

    TRACK = "spotify:track:A"

    class Fake:
        def __init__(self, *, playing=False, state=None, library=None,
                     repeat_state="off", shuffle_state=False, echoes=True):
            self.state = state if state is not None else {
                "item": {"uri": ConfirmationTests.TRACK}, "is_playing": playing,
                "progress_ms": 1000, "device": {"volume_percent": 50},
                "repeat_state": repeat_state, "shuffle_state": shuffle_state}
            self.library = set(library or [])
            self.queue: list = []
            self.echoes = echoes          # False: Spotify never reflects the write
            self.calls: list = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if method == "GET" and path == "/me/player":
                return dict(self.state)
            if method == "GET" and path == "/me/library/contains":
                return [uri in self.library for uri in params["uris"].split(",")]
            if path == "/me/library":
                if self.echoes:
                    for uri in params["uris"].split(","):
                        (self.library.add if method == "PUT" else self.library.discard)(uri)
                return {}
            if method == "PUT" and path == "/me/player/pause":
                if self.echoes:
                    self.state["is_playing"] = False
                return {}
            if method == "POST" and path in ("/me/player/next", "/me/player/previous"):
                if self.echoes:
                    self.state["item"] = {"uri": "spotify:track:next"}
                    self.state["progress_ms"] = 0
                return {}
            if method == "PUT" and path == "/me/player/seek":
                if self.echoes:
                    self.state["progress_ms"] = params["position_ms"]
                return {}
            if method == "PUT" and path == "/me/player/repeat":
                if self.echoes:
                    self.state["repeat_state"] = params["state"]
                return {}
            if method == "PUT" and path == "/me/player/shuffle":
                if self.echoes:
                    self.state["shuffle_state"] = params["state"] == "true"
                return {}
            if method == "POST" and path == "/me/player/queue":
                if self.echoes:
                    self.queue.append(params["uri"])
                return {}
            if method == "GET" and path == "/me/player/queue":
                return {"queue": [{"uri": uri} for uri in self.queue]}
            return {}

    def setUp(self):
        self._delay = sc.VERIFY_DELAY
        sc.VERIFY_DELAY = 0            # no sleeping in tests

    def tearDown(self):
        sc.VERIFY_DELAY = self._delay

    def test_mark_helpers(self):
        self.assertEqual(sc._mark("liked it", True), "liked it ✓")
        self.assertEqual(sc._mark("liked it", False), "liked it ✗")
        self.assertEqual(sc._mark("liked it", None), "liked it")
        self.assertTrue(sc._settles(lambda: True))
        self.assertFalse(sc._settles(lambda: False, tries=2))
        calls = []

        def raises_then_passes():
            calls.append(1)
            if len(calls) < 2:
                raise sc.SpotifyError("offline")
            return True

        self.assertTrue(sc._settles(raises_then_passes, tries=3), "a read error is not confirmed")

    def test_like_and_unlike_are_confirmed_by_a_read_back(self):
        fake = self.Fake()
        self.assertEqual(sc._do("like", fake), f"liked it {sc.CONFIRMED_MARK}")
        self.assertIn(("GET", "/me/library/contains"),
                      [call[:2] for call in fake.calls])
        self.assertEqual(sc._do("unlike", fake), f"removed from liked {sc.CONFIRMED_MARK}")

    def test_like_and_unlike_report_the_state_they_found(self):
        """No vacuous confirmation: nothing changed is said as such (and no write)."""
        unsaved = self.Fake()
        self.assertEqual(sc._do("unlike", unsaved), f"{sc.LIKED_ABSENT} {sc.CONFIRMED_MARK}")
        self.assertNotIn(("DELETE", "/me/library"), [call[:2] for call in unsaved.calls],
                         "an unlike of an unsaved song must not write anything")
        saved = self.Fake(library={self.TRACK})
        self.assertEqual(sc._do("like", saved), f"{sc.LIKED_ALREADY} {sc.CONFIRMED_MARK}")
        self.assertNotIn(("PUT", "/me/library"), [call[:2] for call in saved.calls])

    def test_unlike_also_removes_a_saved_copy_of_the_same_song(self):
        """The played copy and the saved twin are one song to the user."""
        title = "Some Song (feat. Guest)"
        item = {"uri": self.TRACK, "name": title, "duration_ms": 200000,
                "artists": [{"name": "The Band"}]}
        twin = "spotify:track:TWIN"
        fake = self.Fake(state={"item": item, "is_playing": True, "progress_ms": 0},
                         library={twin})
        tracks = {twin: {"uri": twin, "title": title, "duration_ms": 200100,
                         "artists": ["the band"]}}
        old_tracks, old_liked = sc._collection_tracks, sc._COLLECTION["liked"]
        sc._collection_tracks = lambda: tracks
        sc._COLLECTION["liked"] = {twin: "2026-10-04T22:59:27Z"}
        try:
            result = sc._do("unlike", fake)
        finally:
            sc._collection_tracks, sc._COLLECTION["liked"] = old_tracks, old_liked
        self.assertEqual(result, f"removed from liked {sc.CONFIRMED_MARK}")
        self.assertNotIn(twin, fake.library, "the saved twin must be removed too")

    def test_like_sees_a_saved_twin_as_already_liked(self):
        title = "Song"
        item = {"uri": self.TRACK, "name": title, "duration_ms": 100000,
                "artists": [{"name": "Artist"}]}
        twin = "spotify:track:TWIN"
        fake = self.Fake(state={"item": item}, library={twin})
        tracks = {twin: {"uri": twin, "title": title, "duration_ms": 100000,
                         "artists": ["Artist"]}}
        old_tracks, old_liked = sc._collection_tracks, sc._COLLECTION["liked"]
        sc._collection_tracks = lambda: tracks
        sc._COLLECTION["liked"] = {twin: "2026-01-01T00:00:00Z"}
        try:
            result = sc._do("like", fake)
        finally:
            sc._collection_tracks, sc._COLLECTION["liked"] = old_tracks, old_liked
        self.assertEqual(result, f"{sc.LIKED_ALREADY} {sc.CONFIRMED_MARK}")
        self.assertNotIn(self.TRACK, fake.library, "no duplicate copy is saved")

    def test_a_different_recording_is_not_a_copy(self):
        """Same title and artist, but a live version 40 s longer is its own song."""
        item = {"uri": self.TRACK, "name": "Song", "duration_ms": 100000,
                "artists": [{"name": "Artist"}]}
        other = "spotify:track:LIVE"
        sc._COLLECTION.update({
            "data": {other: {"uri": other, "title": "Song", "duration_ms": 140000,
                             "artists": ["Artist"]}},
            "liked": {other: "2026-01-01T00:00:00Z"},
            "mtime": 0.0})
        old_tracks = sc._collection_tracks
        sc._collection_tracks = lambda: sc._COLLECTION["data"]
        try:
            self.assertEqual(sc._liked_copies(item), [])
        finally:
            sc._collection_tracks = old_tracks
            sc._COLLECTION.update({"data": None, "liked": {}, "mtime": 0.0})

    def test_a_write_spotify_ignores_is_marked_not_confirmed(self):
        fake = self.Fake(echoes=False)
        self.assertEqual(sc._do("like", fake), f"liked it {sc.UNCONFIRMED_MARK}")
        self.assertEqual(sc._do("pause", self.Fake(playing=True, echoes=False)),
                         f"pause {sc.UNCONFIRMED_MARK}")

    def test_pause_confirmed(self):
        self.assertEqual(sc._do("pause", self.Fake(playing=True)),
                         f"pause {sc.CONFIRMED_MARK}")

    def test_next_and_prev_confirm_the_track_changed(self):
        self.assertEqual(sc._do("next", self.Fake()), f"next track {sc.CONFIRMED_MARK}")
        self.assertEqual(sc._do("prev", self.Fake()), f"previous track {sc.CONFIRMED_MARK}")
        self.assertEqual(sc._do("next", self.Fake(echoes=False)),
                         f"next track {sc.UNCONFIRMED_MARK}")

    def test_replay_confirms_the_position_went_to_the_start(self):
        fake = self.Fake(state={"item": {"uri": self.TRACK}, "progress_ms": 90000})
        self.assertEqual(sc._do("replay", fake),
                         f"replaying this track from the start {sc.CONFIRMED_MARK}")

    def test_seek_repeat_and_shuffle(self):
        fake = self.Fake()
        self.assertEqual(sc._seek(fake, 30000), f"at 0:31 {sc.CONFIRMED_MARK}")
        self.assertEqual(sc._repeat(fake, "song"), f"repeat song {sc.CONFIRMED_MARK}")
        self.assertEqual(sc._do("shuffleon", fake), f"shuffle on {sc.CONFIRMED_MARK}")
        self.assertEqual(sc._do("shuffleoff", fake), f"shuffle off {sc.CONFIRMED_MARK}")

    def test_queued_song_is_confirmed_in_the_queue(self):
        class Searchable(ConfirmationTests.Fake):
            def request(self, method, path, params=None, body=None, _retry_auth=True):
                if method == "GET" and path == "/search":
                    return {"tracks": {"items": [{
                        "uri": "spotify:track:T9", "id": "T9", "name": "Worth It",
                        "artists": [{"name": "Corbin"}], "duration_ms": 200000,
                        "track_number": 1, "album": {"name": "A", "uri": "spotify:album:A"}}]}}
                return super().request(method, path, params, body, _retry_auth)

        ok = Searchable()
        self.assertEqual(sc._queue_song(ok, "worth it"),
                         f"queued Worth It — Corbin {sc.CONFIRMED_MARK}")
        mute = Searchable(echoes=False)
        self.assertTrue(sc._queue_song(mute, "worth it").endswith(sc.UNCONFIRMED_MARK))


class PlayRetryTests(AlbumCacheCase):
    """`play` accepted by Spotify but not started: retry explicitly, then tell the truth."""

    class Fake:
        def __init__(self, *, body_starts=True):
            self.playing = False
            self.body_starts = body_starts     # False: nothing ever starts
            self.calls = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if method == "GET" and path == "/me/player":
                return {"is_playing": self.playing,
                        "item": {"uri": "spotify:track:T1"},
                        "context": {"uri": "spotify:playlist:p1"},
                        "progress_ms": 42000}
            if path == "/tracks/T1":
                return {"album": {"uri": "spotify:album:A1"}, "track_number": 3}
            if method == "PUT" and path == "/me/player/play":
                # the plain resume (no body) is silently ignored; an explicit
                # context request starts playback - the real desktop-client quirk
                if self.body_starts and body:
                    self.playing = True
                return {}
            return {}

    def setUp(self):
        super().setUp()
        self._delay = sc.VERIFY_DELAY
        sc.VERIFY_DELAY = 0

    def tearDown(self):
        sc.VERIFY_DELAY = self._delay
        super().tearDown()

    def test_an_ignored_resume_is_retried_as_the_album_and_confirmed(self):
        fake = self.Fake()
        self.assertEqual(sc._do("play", fake), f"play {sc.CONFIRMED_MARK}")
        plays = [c[3] for c in fake.calls if c[1] == "/me/player/play"]
        self.assertIsNone(plays[0], "the plain resume goes first")
        self.assertEqual(plays[1], {"context_uri": "spotify:album:A1",
                                    "offset": {"uri": "spotify:track:T1"},
                                    "position_ms": 42000})

    def test_nothing_actually_playing_is_reported_not_hidden(self):
        fake = self.Fake(body_starts=False)
        self.assertEqual(sc._do("play", fake), f"play {sc.UNCONFIRMED_MARK}")


class ClientBridgeTests(unittest.TestCase):
    """Any Spotify client: a refused player write is retried through Spotifast's CLI."""

    class Blocked:
        """A Spotifast device: every player write answers 403 Restriction violated."""

        def __init__(self, device="Spotifast"):
            self.device = device
            self.calls: list = []
            self.state = {"device": {"name": device}, "is_playing": False, "progress_ms": 0,
                          "item": {"uri": "spotify:track:A", "name": "A",
                                   "artists": [{"name": "X"}], "duration_ms": 1000}}

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if method == "GET" and path == "/me/player":
                return dict(self.state)
            if path.startswith("/me/player"):
                raise sc.SpotifyError("403 Restriction violated", 403, None)
            return {}

    def setUp(self):
        self._delay = sc.VERIFY_DELAY
        sc.VERIFY_DELAY = 0

    def tearDown(self):
        sc.VERIFY_DELAY = self._delay

    def test_the_web_api_verbs_map_to_spotifast_cli_verbs(self):
        verb = sc._spotifast_verb
        self.assertEqual(verb("PUT", "/me/player/play", None, {}), ("play",))
        self.assertEqual(verb("PUT", "/me/player/play", None,
                              {"uris": ["spotify:track:T"]}), ("play-uri", "spotify:track:T"))
        self.assertEqual(verb("PUT", "/me/player/play", None,
                              {"context_uri": "spotify:album:B",
                               "offset": {"uri": "spotify:track:T"}}),
                         ("play-uri", "spotify:track:T"))
        self.assertEqual(verb("PUT", "/me/player/pause", None, None), ("pause",))
        self.assertEqual(verb("POST", "/me/player/next", None, None), ("next",))
        self.assertEqual(verb("POST", "/me/player/previous", None, None), ("previous",))
        self.assertEqual(verb("PUT", "/me/player/seek", {"position_ms": 30000}, None),
                         ("seek-to", 30))
        self.assertEqual(verb("PUT", "/me/player/volume", {"volume_percent": 50}, None),
                         ("volume", 50))
        self.assertEqual(verb("PUT", "/me/player/shuffle", {"state": "false"}, None),
                         ("shuffle", "off"))
        self.assertEqual(verb("PUT", "/me/player/repeat", {"state": "track"}, None),
                         ("repeat", "track"))
        self.assertIsNone(verb("POST", "/me/player/queue", {"uri": "spotify:track:T"}, None),
                          "the queue endpoint works on Spotifast - nothing to bridge")

    def test_a_refused_write_on_a_spotifast_device_runs_the_cli(self):
        ran: list = []
        fake = self.Blocked()
        with mock.patch.object(sc, "_spotifast_active", lambda session: True), \
                mock.patch.object(sc, "_spotifast_run", lambda verb: ran.append(verb) or True):
            self.assertEqual(sc._do("pause", fake), f"pause {sc.CONFIRMED_MARK}")
            sc._do("next", fake)
            sc._set_volume(fake, 40)
            sc._seek(fake, 15000)
            sc._player_write(fake, "PUT", "/me/player/play",
                             body={"uris": ["spotify:track:T"]})
        self.assertEqual(ran, [("pause",), ("next",), ("volume", 40),
                               ("seek-to", 15), ("play-uri", "spotify:track:T")])

    def test_a_refusal_from_another_device_is_not_bridged(self):
        ran: list = []
        fake = self.Blocked("Living Room Speaker")
        with mock.patch.object(sc, "_spotifast_active", lambda session: False), \
                mock.patch.object(sc, "_spotifast_run", lambda verb: ran.append(verb) or True):
            with self.assertRaises(sc.SpotifyError):
                sc._player_write(fake, "POST", "/me/player/next")
        self.assertEqual(ran, [], "only a Spotifast device is bridged")

    def test_a_cli_failure_keeps_the_original_error(self):
        fake = self.Blocked()
        with mock.patch.object(sc, "_spotifast_active", lambda session: True), \
                mock.patch.object(sc, "_spotifast_run", lambda verb: False):
            with self.assertRaises(sc.SpotifyError) as caught:
                sc._player_write(fake, "POST", "/me/player/next")
        self.assertEqual(caught.exception.status, 403)

    def test_other_errors_are_never_bridged(self):
        class Quota:
            def request(self, method, path, params=None, body=None, _retry_auth=True):
                raise sc.SpotifyError("429 quota", 429, None)

        with mock.patch.object(sc, "_spotifast_run", lambda verb: True):
            with self.assertRaises(sc.SpotifyError) as caught:
                sc._player_write(Quota(), "POST", "/me/player/next")
        self.assertEqual(caught.exception.status, 429)

    def test_launch_prefers_spotifast_when_it_is_installed(self):
        here = Path(__file__).resolve()          # stands in for an installed exe
        with mock.patch.object(sc, "SPOTIFAST_EXE", here):
            self.assertEqual(sc._client_to_start(), ("spotifast.exe", str(here)))
        with mock.patch.object(sc, "SPOTIFAST_EXE", Path("missing-spotifast.exe")):
            self.assertEqual(sc._client_to_start(), ("spotify.exe", None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
