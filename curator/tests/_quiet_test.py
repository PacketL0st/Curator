"""Run a GUI test script on a private Windows desktop.

Tk tests create real top-level windows. Even parked far off-screen they still map,
put a button on the taskbar and can take foreground focus for a frame - dozens of
times per run. On Windows this module re-launches the test script on a hidden
desktop in the same window station, so its windows never appear on the user's
desktop, never add taskbar buttons there and cannot change focus.

No-op on other platforms and in CI (already non-interactive). Set
CURATOR_SHOW_TEST_WINDOWS=1 to deliberately watch a run on screen.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

DESKTOP_ENV = "CURATOR_TEST_DESKTOP"
SHOW_ENV = "CURATOR_SHOW_TEST_WINDOWS"
DESKTOP_ALL_ACCESS = 0x000F01FF


def should_isolate(env=None, os_name=None) -> bool:
    """True when this run should hop onto a private desktop first."""
    env = os.environ if env is None else env
    os_name = os.name if os_name is None else os_name
    return (os_name == "nt"
            and not env.get(DESKTOP_ENV)
            and not env.get("CI")
            and env.get(SHOW_ENV) != "1")


def _user32():
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateDesktopW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    ]
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.OpenDesktopW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ]
    user32.OpenDesktopW.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    user32.SetThreadDesktop.restype = wintypes.BOOL
    return user32


def current_desktop_name() -> str:
    """Name of the desktop this thread is attached to ("" if unknown)."""
    if os.name != "nt":
        return ""
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
        user32.GetThreadDesktop.restype = wintypes.HANDLE
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetUserObjectInformationW.restype = wintypes.BOOL
        handle = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
        buffer = ctypes.create_unicode_buffer(256)
        needed = wintypes.DWORD()
        if user32.GetUserObjectInformationW(
                handle, 2, buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):   # UOI_NAME
            return buffer.value
    except Exception:  # noqa: BLE001 - diagnostic helper only
        pass
    return ""


def _enter_desktop(name: str) -> bool:
    """Move this thread onto the named desktop before any window exists."""
    user32 = _user32()
    handle = user32.OpenDesktopW(name, 0, False, DESKTOP_ALL_ACCESS)
    if not handle:
        print(f"[quiet-test] could not open test desktop {name!r} "
              f"(WinError {ctypes.get_last_error()}); running on the current desktop",
              file=sys.stderr)
        return False
    if not user32.SetThreadDesktop(handle):
        print(f"[quiet-test] could not join test desktop {name!r} "
              f"(WinError {ctypes.get_last_error()}); running on the current desktop",
              file=sys.stderr)
        user32.CloseDesktop(handle)
        return False
    return True


def _write(chunk: bytes) -> None:
    """Mirror child output without depending on a text/binary stdout."""
    stream = sys.stdout
    buffer = getattr(stream, "buffer", None)
    try:
        if buffer is not None:
            buffer.write(chunk)
            buffer.flush()
        elif stream is not None:
            stream.write(chunk.decode("utf-8", "replace"))
            stream.flush()
    except (OSError, ValueError):
        pass


def _run_on_private_desktop(script: str) -> "int | None":
    user32 = _user32()
    name = f"CuratorTest-{os.getpid()}-{int(time.time() * 1000) % 1000000}"
    desktop = user32.CreateDesktopW(name, None, None, 0, DESKTOP_ALL_ACCESS, None)
    if not desktop:
        print("[quiet-test] could not create a private desktop "
              f"(WinError {ctypes.get_last_error()}); falling back to off-screen windows",
              file=sys.stderr)
        return None
    env = os.environ.copy()
    env[DESKTOP_ENV] = name
    command = [sys.executable, str(Path(script).resolve()), *sys.argv[1:]]
    try:
        proc = subprocess.Popen(
            command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        print(f"[quiet-test] could not start the isolated test process: {exc}",
              file=sys.stderr)
        user32.CloseDesktop(desktop)
        return None

    def pump() -> None:
        for chunk in iter(lambda: proc.stdout.read(4096), b""):
            _write(chunk)

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        code = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = proc.wait()
        raise SystemExit(code if code is not None else 130)
    finally:
        reader.join(timeout=2)
        user32.CloseDesktop(desktop)
    return code


def run_on_hidden_desktop(script: str) -> None:
    """Re-exec `script` on a private desktop (parent) or join it (child).

    Call at the top of a GUI test script, before any Tk window is created:
        if __name__ == "__main__":
            run_on_hidden_desktop(__file__)
    Returns in the child (or when isolation is skipped/unavailable); the parent
    mirrors the child's output and exits with its status code.
    """
    if os.name != "nt":
        return
    name = os.environ.get(DESKTOP_ENV)
    if name:
        _enter_desktop(name)
        return
    if not should_isolate():
        return
    code = _run_on_private_desktop(script)
    if code is not None:
        raise SystemExit(code)
