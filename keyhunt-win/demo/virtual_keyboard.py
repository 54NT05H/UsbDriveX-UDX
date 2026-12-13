#!/usr/bin/env python3
"""Demo tool: emits harmless synthetic fast uniform keystrokes via Win32 SendInput.

WARNING: This script emits synthetic keyboard input to test KeyHunt's detectors.
Only run it on your own machine in a controlled test environment.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time
from ctypes import wintypes

VIRTUAL_DEVICE_NAME = "KeyHunt-Demo-Keyboard"


def generate_uniform_timestamps(
    count: int, interval_ms: float = 5.0, start: float = 1000.0
) -> list[float]:
    """Generate deterministic uniform timestamps for dry-run testing and evaluation."""
    step = interval_ms / 1000.0
    return [start + i * step for i in range(count)]


def send_harmless_text_win32(text: str, interval_ms: float = 5.0) -> None:
    """Emit harmless text using Win32 SendInput (marked LLKHF_INJECTED by Windows)."""
    if os.name != "nt":
        raise RuntimeError("Win32 SendInput demo requires Windows.")

    INPUT_KEYBOARD = 1
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 24)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    delay = max(0.0, interval_ms / 1000.0)
    time.sleep(1.5)
    for ch in text:
        down = INPUT(type=INPUT_KEYBOARD)
        down.union.ki = KEYBDINPUT(0, ord(ch), KEYEVENTF_UNICODE, 0, 0)
        up = INPUT(type=INPUT_KEYBOARD)
        up.union.ki = KEYBDINPUT(0, ord(ch), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        arr = (INPUT * 2)(down, up)
        user32.SendInput(2, arr, ctypes.sizeof(INPUT))
        time.sleep(delay)


def main() -> int:
    print(
        f"WARNING: {VIRTUAL_DEVICE_NAME} emits synthetic input. Run ONLY on your own machine.",
        file=sys.stderr,
    )
    parser = argparse.ArgumentParser(description="Emit harmless uniform synthetic keystrokes")
    parser.add_argument("--text", default="hello", help="Harmless text to type")
    parser.add_argument("--interval-ms", type=float, default=5.0, help="Uniform gap in ms")
    parser.add_argument("--dry-run", action="store_true", help="Print timestamps without SendInput")
    args = parser.parse_args()

    if args.dry_run:
        for ts in generate_uniform_timestamps(len(args.text), args.interval_ms):
            print(f"{ts:.6f}")
        return 0

    send_harmless_text_win32(args.text, interval_ms=args.interval_ms)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
