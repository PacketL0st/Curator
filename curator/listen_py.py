"""Push-to-talk microphone listener, in Python.

Control protocol: READY / hold / send / pause / resume / arm / levels / quiet /
idle, LEVEL=, WAV=, PAUSED, RESUMED. It reaches ready in ~0.15 s and keeps a
short pre-roll so the first syllable of a held key is not lost.

`arm` / `levels` / `idle` drive the hands-free path the GUI uses for "system
command": while armed the listener behaves like --auto (fires once speech is
followed by silence). LEVEL= is streamed only while the ring is on screen -
`levels` while the hands-free input window is open (it implies `arm`), or while
the hold key is down - so idle standby sends no constant event stream; `quiet`
stops the stream again and leaves the listener armed.

    py listen_py.py --device 0 --control <path> [--emit-wav] [--seconds 8]
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
import wave
from array import array
from ctypes import wintypes

MUTEX_NAME = "Local\\bionic-curator-listener"   # one listener per machine
ERROR_ALREADY_EXISTS = 183

RATE = 16000
CHUNK = 1600                 # 50 ms of 16 kHz mono 16-bit: finer speech start/end
BUFFERS = 16                 # same 800 ms of cushion as 8 x 100 ms
MM_WIM_DATA = 0x3C0
CALLBACK_FUNCTION = 0x00030000
PREROLL_MS = 150             # push-to-talk pre-roll
SPEECH_PREROLL_MS = 250      # hands-free: keep only this much audio before speech starts
COOLDOWN_SECONDS = 0.25      # brief mute after a clip fires (was 0.6 s: clipped quick replies)


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
                ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
                ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                ("cbSize", wintypes.WORD)]


class WAVEHDR(ctypes.Structure):
    _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
                ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_void_p),
                ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
                ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]


WAVEINPROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wintypes.UINT,
                                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def _bind(winmm) -> None:
    """The wave API takes 64-bit handles; without argtypes ctypes truncates them."""
    winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.UINT,
                                 ctypes.POINTER(WAVEFORMATEX), ctypes.c_void_p,
                                 ctypes.c_void_p, wintypes.DWORD]
    for name in ("waveInPrepareHeader", "waveInAddBuffer"):
        getattr(winmm, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR),
                                         wintypes.UINT]
    for name in ("waveInStart", "waveInStop", "waveInClose"):
        getattr(winmm, name).argtypes = [ctypes.c_void_p]


class Capture:
    """Rolling capture: always holds the newest `seconds` of audio."""

    def __init__(self, device: int, seconds: int = 8):
        self.winmm = ctypes.windll.winmm
        _bind(self.winmm)
        self.device = device
        self.lock = threading.Lock()
        self.buffer = bytearray(seconds * 32000)
        self.head = 0
        self.filled = 0
        self.last_peak = 0
        self.headers = []
        self.blocks = []
        self.handle = ctypes.c_void_p()
        self._proc = WAVEINPROC(self._on_data)      # the driver holds this pointer

    def _on_data(self, handle, message, instance, param1, param2):
        if message == MM_WIM_DATA and param1:
            # With argtypes set, ctypes demands a real pointer, not the raw
            # integer the driver hands over. Without this cast every re-add
            # raised and capture died once the first 8 buffers ran out (800 ms).
            header_ptr = ctypes.cast(param1, ctypes.POINTER(WAVEHDR))
            header = header_ptr.contents
            size = int(header.dwBytesRecorded)
            if size:
                chunk = ctypes.string_at(header.lpData, size)
                with self.lock:
                    end = self.head + size
                    if end <= len(self.buffer):
                        self.buffer[self.head:end] = chunk
                    else:
                        split = len(self.buffer) - self.head
                        self.buffer[self.head:] = chunk[:split]
                        self.buffer[:end - len(self.buffer)] = chunk[split:]
                    self.head = end % len(self.buffer)
                    self.filled = min(self.filled + size, len(self.buffer))
                    samples = array("h")
                    samples.frombytes(chunk[: size - size % 2])
                    if samples:
                        self.last_peak = max(abs(min(samples)), abs(max(samples)))
            self.winmm.waveInAddBuffer(ctypes.c_void_p(handle), header_ptr,
                                       ctypes.sizeof(WAVEHDR))
        elif param1:
            self.winmm.waveInAddBuffer(ctypes.c_void_p(handle),
                                       ctypes.cast(param1, ctypes.POINTER(WAVEHDR)),
                                       ctypes.sizeof(WAVEHDR))

    def open(self) -> None:
        fmt = WAVEFORMATEX(wFormatTag=1, nChannels=1, nSamplesPerSec=RATE,
                           nAvgBytesPerSec=RATE * 2, nBlockAlign=2, wBitsPerSample=16)
        callback = ctypes.cast(self._proc, ctypes.c_void_p)
        if self.winmm.waveInOpen(ctypes.byref(self.handle), self.device, ctypes.byref(fmt),
                                 callback, None, CALLBACK_FUNCTION):
            raise OSError(f"cannot open capture device {self.device}")
        for _ in range(BUFFERS):
            block = ctypes.create_string_buffer(CHUNK)
            self.blocks.append(block)               # the buffer must outlive the header
            header = ctypes.pointer(WAVEHDR(lpData=ctypes.cast(block, ctypes.c_void_p),
                                            dwBufferLength=CHUNK))
            self.headers.append(header)
            self.winmm.waveInPrepareHeader(self.handle, header, ctypes.sizeof(WAVEHDR))
            self.winmm.waveInAddBuffer(self.handle, header, ctypes.sizeof(WAVEHDR))
        self.winmm.waveInStart(self.handle)

    def _copy_out(self) -> bytes:
        if not self.filled:
            return b""
        size = len(self.buffer)
        start = (self.head - self.filled) % size
        if start + self.filled <= size:
            return bytes(self.buffer[start:start + self.filled])
        return bytes(self.buffer[start:]) + bytes(self.buffer[:self.filled - (size - start)])

    def snapshot(self) -> bytes:
        """Take everything captured so far and empty the ring."""
        with self.lock:
            data = self._copy_out()
            self.filled = 0
            self.last_peak = 0
        return data

    def trim(self, keep_ms: int) -> None:
        """Keep only the newest `keep_ms` of audio - the push-to-talk pre-roll."""
        keep = max(0, int(RATE * 2 * keep_ms / 1000))
        with self.lock:
            if self.filled > keep:
                self.filled = keep

    def close(self) -> None:
        try:
            self.winmm.waveInStop(self.handle)
            self.winmm.waveInClose(self.handle)
        except Exception:  # noqa: BLE001 - closing twice is harmless
            pass


class Endpoint:
    """Hands-free end-of-speech detector driven by real elapsed time.

    The old loop added a fixed 50 ms per iteration but slept 70 ms, so a
    configured 650 ms pause actually took ~910 ms. This counts wall-clock time
    instead, and emits:
      "start"   speech just began (caller trims the ring to a short pre-roll)
      "fire"    speech >= min_speech followed by >= silence_ms of silence
      "discard" a burst shorter than min_speech ended (drop it, do not linger)
      ""        nothing yet

    min_speech_ms defaults to 150: a one-syllable command ("play", "next",
    "pause") measures ~200-250 ms, so the old 300 ms noise filter silently
    dropped them - the intermittent "I said play and nothing happened".
    """

    MAX_STEP_MS = 250.0      # a stalled loop must not count as seconds of silence

    def __init__(self, threshold: int = 900, silence_ms: int = 450,
                 min_speech_ms: int = 150):
        self.threshold = int(threshold)
        self.silence_limit_ms = float(silence_ms)
        self.min_speech_ms = float(min_speech_ms)
        self._last = None
        self.speaking = False
        self.speech_ms = 0.0
        self.silence_ms = 0.0

    def reset(self) -> None:
        self._last = None
        self.speaking = False
        self.speech_ms = 0.0
        self.silence_ms = 0.0

    def update(self, level: int, now: float) -> str:
        if self._last is None:
            self._last = now
        step = max(0.0, min(self.MAX_STEP_MS, (now - self._last) * 1000.0))
        self._last = now
        if level >= self.threshold:
            if not self.speaking:
                self.speaking = True
                # The chunk that opened the burst was heard during `step` - count
                # it, or every phrase lost its first frame and a one-syllable
                # command sat just under the speech threshold.
                self.speech_ms = step
                self.silence_ms = 0.0
                return "start"
            self.speech_ms += step
            self.silence_ms = 0.0
            return ""
        if not self.speaking:
            return ""
        self.silence_ms += step
        if self.silence_ms >= self.silence_limit_ms:
            fired = self.speech_ms >= self.min_speech_ms
            self.reset()
            return "fire" if fired else "discard"
        return ""


def write_wav(path: str, pcm: bytes) -> int:
    """Peak-normalise and write 16 kHz mono; returns the peak level."""
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    peak = max((abs(min(samples)), abs(max(samples))), default=0) if samples else 0
    if peak > 60:
        factor = min(8.0, 26000.0 / peak)
        if factor > 1.0:
            for index, value in enumerate(samples):
                scaled = int(value * factor)
                samples[index] = 32767 if scaled > 32767 else (-32768 if scaled < -32768 else scaled)
    with wave.open(path, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return peak


def claim_single_instance() -> bool:
    """True if this process is the only listener.

    Two listeners share one control file, so a `send` reaches only one of them and
    every utterance is transcribed twice (or more). A named mutex makes that
    impossible: the second one exits immediately.
    """
    global _MUTEX_HANDLE
    kernel32 = ctypes.windll.kernel32
    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return kernel32.GetLastError() != ERROR_ALREADY_EXISTS


_MUTEX_HANDLE = None      # kept alive for the life of the process


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=8)
    parser.add_argument("--control", default="")
    parser.add_argument("--emit-wav", action="store_true")
    parser.add_argument("--preroll-ms", type=int, default=PREROLL_MS)
    parser.add_argument("--auto", action="store_true",
                        help="hands-free: fire on speech followed by silence")
    parser.add_argument("--threshold", type=int, default=900)
    parser.add_argument("--silence-ms", type=int, default=450)
    parser.add_argument("--min-speech-ms", type=int, default=150)
    args = parser.parse_args()

    if not claim_single_instance():
        sys.stdout.write("ERROR=another listener is already running\n")
        sys.stdout.flush()
        return 1

    out_path = os.path.join(os.environ.get("TEMP", "."), f"bionic-py-{os.getpid()}.wav")
    capture = Capture(args.device, args.seconds)
    try:
        capture.open()
    except OSError as exc:
        sys.stdout.write(f"ERROR={exc}\n")
        sys.stdout.flush()
        return 1

    def say(line: str) -> None:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()

    paused = holding = send_now = False
    armed = False           # hands-free listening window (control "arm" / "idle")
    stream_levels = False   # LEVEL= stream on (control "levels" / "quiet")
    next_level = 0.0
    endpoint = Endpoint(args.threshold, args.silence_ms, args.min_speech_ms)
    cooldown = 0.0          # brief mute after a fire, so one sentence cannot
    say("READY")            # fire twice on its own pauses

    while True:
        if args.control and os.path.exists(args.control):
            try:
                with open(args.control, encoding="utf-8") as handle:
                    command = handle.read().strip()
            except OSError:
                command = ""
            try:
                os.remove(args.control)
            except OSError:
                pass
            if command == "quit":
                # another listener wants the mic: stand down cleanly
                capture.close()
                return 0
            if command == "pause" and not paused:
                capture.close()
                paused, holding = True, False
                say("PAUSED")
                continue
            if command == "resume" and paused:
                capture = Capture(args.device, args.seconds)
                capture.open()
                paused = False
                endpoint.reset()
                say("RESUMED")
                continue
            if command == "hold":
                if paused:
                    capture = Capture(args.device, args.seconds)
                    capture.open()
                    paused = False
                capture.trim(args.preroll_ms)        # keep a little run-up
                holding = True
                endpoint.reset()
                continue
            if command == "send":
                holding = False
                if paused:
                    capture = Capture(args.device, args.seconds)
                    capture.open()
                    paused = False
                    continue
                endpoint.reset()
                send_now = True
            if command == "arm":
                # hands-free standby ("system command" / the Mic button): fire on
                # speech followed by silence, no held key needed; no LEVEL= stream
                # because the ring is not on screen in standby
                if paused:
                    capture = Capture(args.device, args.seconds)
                    capture.open()
                    paused = False
                armed = True
                stream_levels = False
                endpoint.reset()
                continue
            if command == "levels":
                # hands-free input window open: the ring is on screen, so stream
                # levels; implies arm so a lost "arm" write cannot leave us deaf
                if paused:
                    capture = Capture(args.device, args.seconds)
                    capture.open()
                    paused = False
                armed = True
                stream_levels = True
                endpoint.reset()
                continue
            if command == "quiet":
                stream_levels = False           # window closed: stop LEVEL= updates
                continue
            if command == "idle":
                armed = False
                stream_levels = False
                endpoint.reset()
                continue

        if paused:
            time.sleep(0.05)
            continue
        if holding:
            now = time.monotonic()
            if now >= next_level:                   # ~16 level updates a second
                say(f"LEVEL={capture.last_peak}")
                next_level = now + 0.06
            time.sleep(0.01)
            continue
        if args.auto or armed:
            now = time.monotonic()
            level = capture.last_peak
            if armed and stream_levels and now >= next_level:
                say(f"LEVEL={level}")           # fills the ring while the window is open
                next_level = now + 0.06
            if now >= cooldown:
                event = endpoint.update(level, now)
                if event == "start":
                    # Drop the silence that came before the phrase. The ring
                    # holds up to `seconds` of audio, and without this every
                    # clip was the full 8 s - 6 s of silence made Whisper ~0.5 s
                    # slower and invited noise hallucinations.
                    capture.trim(SPEECH_PREROLL_MS)
                elif event == "discard":
                    capture.snapshot()           # short noise: drop it, stay ready
                elif event == "fire":
                    send_now = True
                    cooldown = now + COOLDOWN_SECONDS

        if send_now:
            send_now = False
            peak = write_wav(out_path, capture.snapshot())
            say(f"LEVEL={peak}")
            if args.emit_wav:
                say(f"WAV={out_path}")
                say("END")
            continue
        time.sleep(0.02)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)