"""Tests for the voice pipeline: echo guard, matcher, fuzzy library, mix, pre-roll."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import wave
import zipfile
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import listen_py                      # noqa: E402
import curator as sc          # noqa: E402


class EchoGuardTests(unittest.TestCase):
    """Noise read back as the prompt must never become a command."""

    prompt = sc.STT_PROMPT + ", [song], [artist]"

    def test_prompt_echo_is_rejected(self):
        self.assertTrue(sc._prompt_echo("play, resume, play, resume,", self.prompt))

    def test_short_real_commands_survive(self):
        for phrase in ("next", "play next", "volume 50", "play [song]",
                       "queue playlist [playlist]"):
            self.assertFalse(sc._prompt_echo(phrase, self.prompt), phrase)

    def test_one_breath_system_command_survives_even_with_title_hotwords(self):
        # Regression: every word of "system command play [song]" is in the
        # command prompt + the "[song]" hotword, so the old echo guard threw
        # the whole one-breath request away (transcribed -> None).
        for prompt in (self.prompt, sc.STT_PROMPT + ", [song]"):
            self.assertFalse(
                sc._prompt_echo("System command play [song].", prompt), prompt)
            self.assertFalse(sc._prompt_echo("system commands next", prompt), prompt)
            self.assertFalse(sc._prompt_echo("Hey spotify play [song].", prompt), prompt)
            self.assertFalse(sc._prompt_echo("Hey spotify next", prompt), prompt)

    def test_prompt_noise_without_wake_is_still_rejected(self):
        self.assertTrue(sc._prompt_echo("play, pause, next, back, play", self.prompt))


class EndpointTests(unittest.TestCase):
    """Hands-free end-of-speech timing: wall clock, not a slower fixed tick."""

    @staticmethod
    def drive(endpoint, levels, step=0.05, start=0.0):
        events, now = [], start
        for level in levels:
            event = endpoint.update(level, now)
            if event:
                events.append((round(now, 3), event))
            now += step
        return events

    def test_fires_after_real_silence_not_slower_loop_time(self):
        endpoint = listen_py.Endpoint(threshold=900, silence_ms=650, min_speech_ms=350)
        # 0.50 s of speech (0.00..0.45), then silence: the clip must fire 650 ms
        # after the last loud tick (1.10 s), not the ~910 ms the old loop took.
        events = self.drive(endpoint, [2000] * 10 + [0] * 30)
        self.assertEqual(events[0], (0.0, "start"))
        fired = [at for at, kind in events if kind == "fire"]
        self.assertEqual(fired, [1.1])

    def test_short_noise_is_discarded_and_does_not_linger_speaking(self):
        endpoint = listen_py.Endpoint(threshold=900, silence_ms=450, min_speech_ms=300)
        events = self.drive(endpoint, [2000, 2000] + [0] * 20)
        self.assertIn("discard", [kind for _at, kind in events])
        self.assertNotIn("fire", [kind for _at, kind in events])
        self.assertFalse(endpoint.speaking, "short noise must not stay 'speaking'")
        # A real request after the noise still fires normally.
        events = self.drive(endpoint, [2000] * 10 + [0] * 20, start=10.0)
        self.assertIn("start", [kind for _at, kind in events])
        self.assertIn("fire", [kind for _at, kind in events])

    def test_a_one_syllable_command_fires_with_the_default_filter(self):
        # "play" is ~250 ms of speech; the old 300 ms noise filter dropped it,
        # which is why short commands were intermittently ignored. 13 ticks at
        # the listener's 20 ms loop = 260 ms of speech.
        self.assertEqual(listen_py.Endpoint().min_speech_ms, 150)
        endpoint = listen_py.Endpoint()               # defaults: 900 / 450 / 150
        events = self.drive(endpoint, [2000] * 13 + [0] * 30, step=0.02)
        self.assertEqual([kind for _at, kind in events if kind == "fire"], ["fire"])
        old = listen_py.Endpoint(threshold=900, silence_ms=450, min_speech_ms=300)
        events = self.drive(old, [2000] * 13 + [0] * 30, step=0.02)
        self.assertIn("discard", [kind for _at, kind in events],
                      "the old 300 ms filter really did drop it")

    def test_a_click_is_still_discarded(self):
        endpoint = listen_py.Endpoint()
        events = self.drive(endpoint, [2000, 2000] + [0] * 30, step=0.02)
        self.assertIn("discard", [kind for _at, kind in events])
        self.assertNotIn("fire", [kind for _at, kind in events])


class MatcherAdditionsTests(unittest.TestCase):
    def test_one_breath_system_command_matches_play(self):
        self.assertEqual(sc._match_phrase("System command play [song]."), "play:[song]")
        self.assertEqual(sc._match_phrase("system commands, play [song]"), "play:[song]")

    def test_hey_spotify_is_an_interchangeable_wake_phrase(self):
        # the matcher sees the raw transcript in the CLI path, wake phrase included
        self.assertEqual(sc._match_phrase("Hey Spotify play [song]."), "play:[song]")
        self.assertEqual(sc._match_phrase("hey, spotify next"), "next")
        self.assertIsNone(sc._match_phrase("hey spotify"),
                          "the phrase alone is the GUI's activation, not a command")
        for phrase in ("system command", "System command", "hey spotify",
                       "Hey, Spotify", "hey, spotify!"):
            self.assertTrue(sc.WAKE_RE.search(phrase), phrase)
        self.assertIsNone(sc.WAKE_RE.search("hey there, sports fans"))
        self.assertIsNone(sc.WAKE_RE.search("the ecosystem command"))

    def test_mix_amount_first(self):
        self.assertEqual(sc._match_phrase("mix 25 [song]"), "mix:[song]|25|queue")

    def test_mix_amount_first_multiword_song(self):
        self.assertEqual(sc._match_phrase("mix 12 [song]"), "mix:[song]|12|queue")

    def test_mix_old_amount_last_still_works(self):
        self.assertEqual(sc._match_phrase("mix [song] 25"), "mix:[song]|25|queue")

    def test_mix_defaults_to_queue(self):
        # queueing leaves nothing behind, so it is the default
        self.assertEqual(sc._match_phrase("mix [song]"), "mix:[song]|queue")

    def test_mix_spoken_amount_word(self):
        # speech arrives as words: "mix twelve [song]" must mean 12, not 20
        self.assertEqual(sc._match_phrase("mix twelve [song]"), "mix:[song]|12|queue")

    def test_mix_spoken_compound_amount(self):
        self.assertEqual(sc._match_phrase("mix twenty five [song]"), "mix:[song]|25|queue")

    def test_mix_amount_last_as_a_word(self):
        self.assertEqual(sc._match_phrase("mix [song] twelve"), "mix:[song]|12|queue")

    def test_mix_amount_with_playlist(self):
        self.assertEqual(sc._match_phrase("mix 12 [song] playlist"), "mix:[song]|12|playlist")

    def test_mix_playlist_is_opt_in(self):
        self.assertEqual(sc._match_phrase("mix [song] playlist"), "mix:[song]|playlist")

    def test_mix_queue_with_amount(self):
        self.assertEqual(sc._match_phrase("mix 8 [song] queue"), "mix:[song]|8|queue")

    def test_mix_alone_is_not_a_command(self):
        self.assertIsNone(sc._match_phrase("mix"))

    def test_undo(self):
        self.assertEqual(sc._match_phrase("undo"), "undo")

    def test_history_phrasings(self):
        for phrase in ("history", "what did i play", "recent plays"):
            self.assertEqual(sc._match_phrase(phrase), "history", phrase)

    def test_replay_phrasings(self):
        for phrase in ("replay", "replay the last song", "play last", "last song",
                       "play it again", "play that again"):
            self.assertEqual(sc._match_phrase(phrase), "replay", phrase)

    def test_replay_does_not_match_playing_or_the_song_word_replay(self):
        # "replaying" is not the command, and "play replay" asks for a song by name
        self.assertIsNone(sc._match_phrase("replaying"))
        self.assertEqual(sc._match_phrase("play song replay"), "song:replay")

    def test_playlist_named_mix_is_not_a_mix_command(self):
        self.assertEqual(sc._match_phrase("play mix tape"), "play:mix tape")

    def test_queue_garbling_still_works(self):
        self.assertEqual(sc._match_phrase("Q-artist [artist]"),
                         "queueartist:[artist]")


class SplitWakeTests(unittest.TestCase):
    """The wake phrases must survive what real speech recognition writes."""

    def test_exact_phrases(self):
        self.assertEqual(sc.split_wake("hey spotify"), ("", ""))
        self.assertEqual(sc.split_wake("Hey, Spotify!"), ("", ""))
        self.assertEqual(sc.split_wake("hey spotify play [song]"), ("", "play [song]"))
        self.assertEqual(sc.split_wake("system command"), ("", ""))
        self.assertEqual(sc.split_wake("system commands next"), ("", "next"))
        self.assertEqual(sc.split_wake("System, command: pause"), ("", "pause"))

    def test_hey_spotify_sound_alikes(self):
        cases = {
            "hey spotifi": ("", ""),                 # tiny.en drops the final sound
            "hey spot if I": ("", ""),                # ...or splits it
            "hey spot if I play [song]": ("", "play [song]"),
            "hey spotiphy": ("", ""),
            "a spotify play [song]": ("", "play [song]"),
            "spodify next": ("", "next"),            # American flap: d for t
            "heyspotify": ("", ""),                 # run together
            "hey spot play [song]": ("", "play [song]"),   # clipped ending
            "spotify play [song]": ("", "play [song]"),    # onset trim cut "hey"
            "spot a fi": ("", ""),
            "hay spotify": ("", ""),
            "ok spotify next": ("", "next"),
            "uh spotify": ("", ""),
        }
        for phrase, expected in cases.items():
            self.assertEqual(sc.split_wake(phrase), expected, phrase)

    def test_system_command_sound_alikes(self):
        self.assertEqual(sc.split_wake("systems command"), ("", ""))
        self.assertEqual(sc.split_wake("system comand play [song]"), ("", "play [song]"))
        self.assertEqual(sc.split_wake("systemcommand next"), ("", "next"))

    def test_ordinary_speech_never_activates_the_mic(self):
        for phrase in ("play spotify playlist", "play worth it", "hey there",
                       "what is playing", "spot", "hey", "the system commanded",
                       "next", "hey, does Monday work?"):
            self.assertIsNone(sc.split_wake(phrase), phrase)

    def test_everyday_sentences_with_similar_words_never_activate_the_mic(self):
        # Regression: the old s-p-t-f consonant skeleton matched ordinary words,
        # woke the mic and even ran the rest of the sentence as a command
        # ("hey speed it up" -> request "it up", "a spot of tea" -> "tea").
        for phrase in ("a spot of tea", "spot of lunch", "and spot of rain",
                       "a spit of rain", "spit of rain", "spotted", "spite",
                       "spiteful", "hey speed it up", "hey, speed it up",
                       "hey spit it out", "hey spout", "he sped off", "hi speed",
                       "hey, in spite of that", "he spotted me", "a special treat",
                       "the speed of light", "he spoke about it", "a spotted dog"):
            self.assertIsNone(sc.split_wake(phrase), phrase)

    def test_wake_inside_a_longer_phrase_keeps_the_text_before_it(self):
        self.assertEqual(sc.split_wake("play system command"), ("play", ""))
        self.assertEqual(sc.split_wake("play hey spotify"), ("play", ""))


class WakePhraseConfigTests(unittest.TestCase):
    """Settings -> Activation Phrases: up to three phrases, saved in config.json."""

    def setUp(self):
        self._saved = sc.wake_phrases()

    def tearDown(self):
        sc.set_wake_phrases(self._saved)          # the module state is global

    def test_defaults_are_system_command_and_hey_spotify(self):
        self.assertEqual(sc.DEFAULT_WAKE_PHRASES, ("system command", "hey spotify"))
        self.assertEqual(sc.MAX_WAKE_PHRASES, 3)
        sc.set_wake_phrases(None)
        self.assertEqual(sc.wake_phrases(), ["system command", "hey spotify"])
        self.assertTrue(sc.WAKE_RE.search("hey spotify"))
        self.assertTrue(sc.WAKE_RE.search("System command"))

    def test_cleaned_deduped_and_capped_at_three(self):
        stored = sc.set_wake_phrases(["  Hey  Jarvis ", "hey jarvis", "a", "??",
                                      "OK, Curator!", "wake up", "fourth one"])
        self.assertEqual(stored, ["hey jarvis", "ok curator", "wake up"])
        self.assertEqual(sc.wake_phrases(), stored)
        self.assertEqual(sc.normalize_wake_phrase("  Hey,  Jarvis! "), "hey jarvis")
        self.assertEqual(sc.normalize_wake_phrase("a"), "")

    def test_nothing_usable_brings_the_defaults_back(self):
        for value in ([], [""], [" "], ["a"], None):
            self.assertEqual(sc.set_wake_phrases(value), ["system command", "hey spotify"],
                             value)

    def test_custom_phrase_wakes_and_splits_the_request(self):
        sc.set_wake_phrases(["hey jarvis"])
        self.assertEqual(sc.split_wake("hey jarvis"), ("", ""))
        self.assertEqual(sc.split_wake("Hey, Jarvis! play [song]"), ("", "play [song]"))
        self.assertEqual(sc.split_wake("heyjarvis next"), ("", "next"))   # run together
        self.assertEqual(sc.split_wake("hey jarvis! next"), ("", "next"))
        self.assertTrue(sc.WAKE_RE.search("hey jarvis"))
        self.assertIsNone(sc.split_wake("hey there, sports fans"))
        self.assertIsNone(sc.split_wake("jarvis"))          # never a bare part

    def test_a_dropped_builtin_phrase_no_longer_wakes(self):
        sc.set_wake_phrases(["hey jarvis"])
        self.assertIsNone(sc.split_wake("hey spotify play [song]"))
        self.assertIsNone(sc.split_wake("hey spotifi"))
        self.assertIsNone(sc.split_wake("systems command next"))
        self.assertIsNone(sc.split_wake("system command"))
        self.assertFalse(sc.WAKE_RE.search("system command"))

    def test_builtin_sound_alikes_only_while_that_phrase_is_configured(self):
        sc.set_wake_phrases(["hey jarvis", "system command"])
        self.assertEqual(sc.split_wake("systems command next"), ("", "next"))
        self.assertEqual(sc.split_wake("system comand play [song]"), ("", "play [song]"))
        self.assertIsNone(sc.split_wake("hey spotifi"))
        sc.set_wake_phrases(["hey jarvis", "hey spotify"])
        self.assertEqual(sc.split_wake("hey spotifi next"), ("", "next"))
        self.assertIsNone(sc.split_wake("systems command next"))

    def test_custom_phrases_join_the_recognition_prompt(self):
        sc.set_wake_phrases(["hey jarvis", "ok curator"])
        prompt = sc.stt_prompt()
        self.assertTrue(prompt.startswith(sc.STT_PROMPT))
        self.assertIn("hey jarvis", prompt)
        self.assertIn("ok curator", prompt)
        sc.set_wake_phrases([])
        self.assertEqual(sc.stt_prompt(), sc.STT_PROMPT,
                         "the defaults are already in the base prompt")

    def test_voice_help_lists_the_active_phrases(self):
        sc.set_wake_phrases(["hey jarvis", "ok curator"])
        mic = dict(sc.voice_help())["mic"]
        self.assertIn("hey jarvis / ok curator", mic)
        self.assertIn("hey jarvis <request>", mic)
        self.assertIn("ok curator <request>", mic)
        self.assertEqual([group for group, _ in sc.voice_help()],
                         [group for group, _ in sc.VOICE_HELP])
        sc.set_wake_phrases([])
        self.assertEqual(dict(sc.voice_help())["mic"], dict(sc.VOICE_HELP)["mic"])

    def test_prompt_echo_guard_follows_custom_phrases(self):
        sc.set_wake_phrases(["hey jarvis"])
        # "hey jarvis play [song]" is a request, never a read-back of the prompt
        self.assertFalse(sc._prompt_echo("hey jarvis play [song]"))
        self.assertEqual(sc._match_phrase("hey jarvis play [song]"), "play:[song]")

    def test_load_config_installs_and_saves_clean_phrases(self):
        old_path = sc.CONFIG_PATH
        with tempfile.TemporaryDirectory() as folder:
            sc.CONFIG_PATH = Path(folder) / "config.json"
            try:
                sc.CONFIG_PATH.write_text(json.dumps(
                    {"client_id": "test-id", "wake_phrases": ["  Hey Jarvis ", ""]}),
                    encoding="utf-8")
                config = sc.load_config()
                self.assertEqual(config["wake_phrases"], ["hey jarvis"])
                self.assertEqual(sc.wake_phrases(), ["hey jarvis"])
                self.assertEqual(sc.split_wake("hey jarvis next"), ("", "next"))
                self.assertIsNone(sc.split_wake("hey spotify next"))
                # no key at all -> defaults
                sc.CONFIG_PATH.write_text(json.dumps({"client_id": "test-id"}),
                                          encoding="utf-8")
                config = sc.load_config()
                self.assertEqual(config["wake_phrases"], ["system command", "hey spotify"])
            finally:
                sc.CONFIG_PATH = old_path


class RingBufferTests(unittest.TestCase):
    """Capture without hardware: the ring logic is what the pre-roll depends on."""

    def make(self, seconds=2):
        return listen_py.Capture(0, seconds)          # __init__ never opens the mic

    def test_trim_keeps_the_newest_audio(self):
        cap = self.make()
        data = bytes(range(256)) * 125                # 32000 bytes = 1 s
        cap.buffer[:len(data)] = data
        cap.head = len(data)
        cap.filled = len(data)
        cap.trim(10)                                  # 10 ms = 320 bytes
        self.assertEqual(len(cap.snapshot()), 320)
        self.assertEqual(cap.snapshot(), b"")

    def test_snapshot_handles_wrap_around(self):
        cap = self.make()
        cap.buffer[:] = b"\x01" * len(cap.buffer)
        cap.head = 100
        cap.filled = len(cap.buffer)
        self.assertEqual(len(cap.snapshot()), len(cap.buffer))

    def test_speech_preroll_keeps_250_ms_not_the_full_ring(self):
        cap = self.make(seconds=8)
        cap.buffer[:] = b"\x01" * len(cap.buffer)
        cap.head = 0
        cap.filled = len(cap.buffer)
        cap.trim(listen_py.SPEECH_PREROLL_MS)
        self.assertEqual(len(cap.snapshot()), 8000, "250 ms at 16 kHz mono 16-bit")

    def test_write_wav_normalises_quiet_audio(self):
        pcm = array("h", [0, 50, -50, 100, -100] * 8).tobytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip.wav"
            peak = listen_py.write_wav(str(path), pcm)
            self.assertEqual(peak, 100)
            with wave.open(str(path)) as handle:
                self.assertEqual(handle.getframerate(), 16000)
                self.assertEqual(handle.getnchannels(), 1)
                samples = array("h")
                samples.frombytes(handle.readframes(handle.getnframes()))
                # gain is capped at 8x on purpose (peak 100 becomes 800), so the
                # check is "it was scaled up", not "it reaches full scale"
                self.assertEqual(max(samples), 800)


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


class WhisperLoadTests(unittest.TestCase):
    """Preload and the first clip share one model load - never two copies."""

    def test_preload_and_first_use_load_the_model_once(self):
        made: list = []

        class FakeModel:
            def __init__(self, name, device=None, compute_type=None, cpu_threads=None):
                time.sleep(0.1)             # slow load so both callers overlap
                made.append((name, cpu_threads))

        old_module = sys.modules.get("faster_whisper")
        old_whisper = dict(sc._WHISPER)
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        sc._WHISPER.update({"model": None, "name": None})
        try:
            sc.preload_local_stt({"local_stt": {"enabled": True, "model": "tiny.en"}})
            model = sc._load_whisper("tiny.en")    # arrives while the preload is running
            again = sc._load_whisper("tiny.en")
            self.assertIs(model, again)
            expected_threads = min(8, max(1, os.cpu_count() or 4))
            self.assertEqual(made, [("tiny.en", expected_threads)],
                             "the model must be loaded exactly once")
            self.assertIs(sc._WHISPER["model"], model)
        finally:
            if old_module is None:
                sys.modules.pop("faster_whisper", None)
            else:
                sys.modules["faster_whisper"] = old_module
            sc._WHISPER.update(old_whisper)

    def test_preload_warms_the_model_once(self):
        warmed: list[int] = []

        class FakeModel:
            def __init__(self, name, device=None, compute_type=None, cpu_threads=None):
                pass

            def transcribe(self, audio, **kw):
                warmed.append(len(audio))
                return [], None

        old_module = sys.modules.get("faster_whisper")
        old_whisper = dict(sc._WHISPER)
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        sc._WHISPER.update({"model": None, "name": None, "warmed": None})
        try:
            sc.preload_local_stt({"local_stt": {"enabled": True, "model": "tiny.en"}})
            deadline = time.monotonic() + 2.0
            while sc._WHISPER.get("warmed") != "tiny.en" and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(sc._WHISPER.get("warmed"), "tiny.en")
            self.assertEqual(warmed, [8000], "one 0.5 s silent warm-up pass")
            sc._warm_local_stt("tiny.en")          # already warm: no second pass
            self.assertEqual(warmed, [8000])
        finally:
            if old_module is None:
                sys.modules.pop("faster_whisper", None)
            else:
                sys.modules["faster_whisper"] = old_module
            sc._WHISPER.update(old_whisper)


class ClipSamplesTests(unittest.TestCase):
    """Our own 16 kHz mono clips skip faster-whisper's PyAV decode (~34 ms)."""

    @staticmethod
    def _wav(path, rate=16000, channels=1, width=2):
        import wave
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(channels)
            handle.setsampwidth(width)
            handle.setframerate(rate)
            handle.writeframes(b"\x00\x40" * (channels * 4))   # 16384 = 0.5 full scale
        return path

    def test_listener_format_becomes_normalised_float_samples(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as folder:
            path = self._wav(Path(folder) / "clip.wav")
            samples = sc._clip_samples(path)
        self.assertIsInstance(samples, np.ndarray)
        self.assertEqual(samples.dtype, np.float32)
        self.assertEqual(len(samples), 4)
        self.assertTrue(np.allclose(samples, 0.5))

    def test_other_formats_fall_back_to_the_path_decode(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertIsNone(sc._clip_samples(self._wav(folder / "stereo.wav", channels=2)))
            self.assertIsNone(sc._clip_samples(self._wav(folder / "rate.wav", rate=44100)))
            self.assertIsNone(sc._clip_samples(self._wav(folder / "byte.wav", width=1)))
            self.assertIsNone(sc._clip_samples(folder / "missing.wav"))
            self.assertIsNone(sc._clip_samples(folder))          # a directory, not a wav

    def test_local_transcribe_hands_the_model_samples_not_a_path(self):
        seen: list = []

        class FakeModel:
            def transcribe(self, audio, **kw):
                seen.append(audio)
                return [], None

        old_load, old_whisper = sc._load_whisper, dict(sc._WHISPER)
        sc._load_whisper = lambda name: FakeModel()
        cfg = {"local_stt": {"enabled": True, "model": "tiny.en"}}
        try:
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                sc._local_transcribe(self._wav(folder / "clip.wav"), cfg)
                sc._local_transcribe(self._wav(folder / "hi.wav", rate=44100), cfg)
        finally:
            sc._load_whisper = old_load
            sc._WHISPER.update(old_whisper)
        self.assertFalse(isinstance(seen[0], str), "our clip is passed as samples")
        self.assertEqual(seen[1], str(seen[1]), "other formats still go through the path decode")


class ListenerArmTests(unittest.TestCase):
    """`arm` / `idle` control commands: the hands-free window the GUI opens."""

    class FakeCapture:
        """No microphone: the test drives the peak level by hand."""

        last_peak = 0
        trims: list = []
        snapshots = 0

        def __init__(self, device, seconds=8):
            pass

        def open(self):
            pass

        def close(self):
            pass

        def trim(self, ms):
            type(self).trims.append(ms)

        def snapshot(self):
            type(self).snapshots += 1
            return b""

    def test_hands_free_controls_arm_levels_quiet_and_idle(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = Path(tmp) / "voice.control"
            out = io.StringIO()
            fake = self.FakeCapture
            fake.last_peak = 0
            fake.trims = []
            fake.snapshots = 0
            original_capture = listen_py.Capture
            original_claim = listen_py.claim_single_instance
            original_argv, original_stdout = sys.argv, sys.stdout
            listen_py.Capture = fake
            listen_py.claim_single_instance = lambda: True
            sys.argv = ["listen_py.py", "--device", "0", "--control", str(control),
                        "--threshold", "900", "--silence-ms", "50",
                        "--min-speech-ms", "50", "--emit-wav", "--seconds", "2"]
            sys.stdout = out
            try:
                worker = threading.Thread(target=listen_py.main, daemon=True)
                worker.start()
                deadline = time.time() + 3
                while time.time() < deadline and "READY" not in out.getvalue():
                    time.sleep(0.02)
                self.assertIn("READY", out.getvalue())
                fake.last_peak = 2000                 # loud: speech in progress
                time.sleep(0.25)
                self.assertNotIn("WAV=", out.getvalue(), "fired hands-free while not armed")
                self.assertNotIn("LEVEL=", out.getvalue(), "streamed levels while not armed")
                control.write_text("arm", encoding="utf-8")   # standby: armed, ring off screen
                fake.last_peak = 0
                time.sleep(0.3)
                self.assertNotIn("LEVEL=", out.getvalue(),
                                 "standby must not stream levels (the ring is not drawn)")
                control.write_text("levels", encoding="utf-8")  # hands-free window open
                deadline = time.time() + 3
                while time.time() < deadline and "LEVEL=" not in out.getvalue():
                    time.sleep(0.02)
                self.assertIn("LEVEL=", out.getvalue(), "levels: no live level stream")
                fake.last_peak = 2000                 # a beat of speech above threshold
                time.sleep(0.15)
                fake.last_peak = 0                    # then silence: the phrase ends
                deadline = time.time() + 3
                while time.time() < deadline and "WAV=" not in out.getvalue():
                    time.sleep(0.02)
                self.assertIn("WAV=", out.getvalue(), "the armed window never heard speech")
                self.assertIn(listen_py.SPEECH_PREROLL_MS, fake.trims,
                              "speech start must trim the ring to the 250 ms pre-roll")
                control.write_text("quiet", encoding="utf-8")   # window closed again
                time.sleep(0.1)
                quiet_levels = out.getvalue().count("LEVEL=")
                time.sleep(0.4)
                self.assertEqual(out.getvalue().count("LEVEL="), quiet_levels,
                                 "quiet must stop the LEVEL= stream")
                control.write_text("idle", encoding="utf-8")
                time.sleep(0.7)                       # let the post-fire cooldown pass
                before = out.getvalue().count("WAV=")
                fake.last_peak = 2000
                time.sleep(0.5)
                self.assertEqual(out.getvalue().count("WAV="), before,
                                 "the listener kept firing after idle")
                control.write_text("quit", encoding="utf-8")
                worker.join(timeout=3)
                self.assertFalse(worker.is_alive())
            finally:
                listen_py.Capture = original_capture
                listen_py.claim_single_instance = original_claim
                sys.argv, sys.stdout = original_argv, original_stdout


class HistoryTests(unittest.TestCase):
    def test_describe_play_is_readable(self):
        row = {"end_time": "2026-12-29T04:56:07.308Z", "title": "[song]",
               "artists": ["[artist]"]}
        self.assertEqual(sc.describe_play(row), "04:56  [song] - [artist]")

    def test_recent_plays_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plays.jsonl"
            rows = [{"title": f"song{i}", "artists": ["a"], "end_time": f"2026-12-29T0{i}:00:00Z"}
                    for i in range(1, 4)]
            path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            original = sc.PLAYS_PATH
            sc.PLAYS_PATH = path
            try:
                newest = sc.recent_plays(2)
            finally:
                sc.PLAYS_PATH = original
            self.assertEqual([r["title"] for r in newest], ["song3", "song2"])

    def test_skip_report_counts_and_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            skips = Path(tmp) / "skips.jsonl"
            plays = Path(tmp) / "plays.jsonl"
            skips.write_text("\n".join(json.dumps({"title": "A", "artists": ["x"]})
                                       for _ in range(3)), encoding="utf-8")
            skips.write_text(skips.read_text(encoding="utf-8") + "\n"
                             + json.dumps({"title": "B", "artists": ["y"]}), encoding="utf-8")
            plays.write_text(json.dumps({"title": "A", "artists": ["x"]}), encoding="utf-8")
            old_skips, old_plays = sc.SKIPS_PATH, sc.PLAYS_PATH
            sc.SKIPS_PATH, sc.PLAYS_PATH = skips, plays
            try:
                rows = sc.skip_report()
            finally:
                sc.SKIPS_PATH, sc.PLAYS_PATH = old_skips, old_plays
            self.assertIn("3 skips / 1 plays - A - x", rows[0])
            self.assertIn("1 skips / 0 plays - B - y", rows[1])


#: One verified phrase per help group, so the docs cannot drift from the matcher.
DOCUMENTED = {
    "playback": ("next", "next"),
    "mic": ("system command", "help"),
    "music": ("play song [song]", "song:[song]"),
    "mix": ("mix 12 [song]", "mix:[song]|12|queue"),
    "history": ("what did i play", "history"),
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
        groups = {name for name, _examples in sc.VOICE_HELP}
        self.assertEqual(groups - set(DOCUMENTED), set(), "add a sample for new groups")

    def test_every_sample_matches_its_action(self):
        for group, (phrase, expected) in DOCUMENTED.items():
            self.assertEqual(sc._match_phrase(phrase), expected, group)

    def test_clear_queue_phrasings(self):
        for phrase in ("clear queue", "clear the queue", "empty the queue"):
            self.assertEqual(sc._match_phrase(phrase), "clearqueue", phrase)

    def test_replay_is_documented_and_works(self):
        playback = dict(sc.VOICE_HELP)["playback"]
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

    def test_hotwords_are_titles_from_the_library(self):
        self.require_library()
        words = sc.hotword_titles(3)
        self.assertTrue(words)
        self.assertGreaterEqual(len(words), 3)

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
                    "curator/appearance.json", "curator/snapshots/plays.jsonl",
                    "curator/backups/code.zip",
                    "curator/toastify-watch.ps1", "AGENT_NOTES.md", "../outside.txt",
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


if __name__ == "__main__":
    unittest.main(verbosity=2)