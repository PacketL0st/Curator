import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import curator as sc  # noqa: E402


class PhraseTests(unittest.TestCase):
    """The matcher is where every voice regression has come from: pin it down."""

    CASES = {
        # plain transport
        "next": "next",
        "skip": "next",
        "previous": "prev",
        "back": "prev",
        "pause": "pause",
        # "stop" is the microphone (same as stop listening); music-pause keeps
        # "pause" and the explicit "stop the music" forms.
        "stop": "quit",
        "stop music": "pause",
        "stop the music": "pause",
        "stop playback": "pause",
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
        "queue nutcase": "queue:nutcase",
        "queue song fireflies": "queue:fireflies",
        "play drive": "play:drive",
        "play song nutcase": "song:nutcase",
        "play album currents": "album:currents",
        "play artist bad omens": "artist:bad omens",
        "queue i,me,myself by g-eazy": "queue:i,me,myself by g-eazy",
        # whole-string scanning with garbage prefixes
        "ququeue iqueue i,me,myself by g-eazy": "queue:i,me,myself by g-eazy",
        "um queue nutcase": "queue:nutcase",
        "okay next": "next",
        "hey play song fireflies": "song:fireflies",
        "can you play album currents": "album:currents",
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
        for phrase in ("", "   ", "the merits last", "blah blah"):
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


class PlayResumeTests(unittest.TestCase):
    class Fake:
        def __init__(self):
            self.calls = []

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            return {}

    class NoDevice(Fake):
        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.calls.append((method, path, params, body))
            if path == "/me/player/play" and params is None:
                raise sc.SpotifyError("Player command failed: No active device found", 404)
            if path == "/me/player/devices":
                return {"devices": [{"id": "dev1", "type": "Computer"}]}
            return {}

    def test_play_resumes_normally(self):
        fake = self.Fake()
        self.assertEqual(sc._do("play", fake), "play")
        self.assertEqual(fake.calls, [("PUT", "/me/player/play", None, None)])

    def test_play_wakes_a_device_when_none_is_active(self):
        fake = self.NoDevice()
        self.assertEqual(sc._do("play", fake), "play")
        self.assertEqual(fake.calls[-1][:2], ("PUT", "/me/player/play"))
        self.assertEqual(fake.calls[-1][2], {"device_id": "dev1"})


class VolumeTests(unittest.TestCase):
    class Fake:
        def __init__(self):
            self.sent = None

        def request(self, method, path, params=None, body=None, _retry_auth=True):
            self.sent = params
            return {}

    def test_clamps(self):
        for target, expected in ((50, 50), (150, 100), (-20, 0), (0, 0), (100, 100)):
            fake = self.Fake()
            sc._set_volume(fake, target)
            self.assertEqual(fake.sent["volume_percent"], expected, target)


if __name__ == "__main__":
    unittest.main(verbosity=2)
