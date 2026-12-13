#!/usr/bin/env python3
"""Demo tool: emits harmless synthetic human-like irregular keystrokes via Win32 SendInput.

WARNING: This script emits synthetic keyboard input to test KeyHunt's detectors.
Only run it on your own machine in a controlled test environment.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time

VIRTUAL_DEVICE_NAME = "KeyHunt-Demo-Keyboard"


def generate_human_timestamps(
    count: int,
    mean_ms: float = 140.0,
    seed: int | None = 42,
    start: float = 1000.0,
) -> list[float]:
    """Generate irregular human-like timestamps."""
    rng = random.Random(seed)
    timestamps = [start]
    t = start
    for _ in range(max(0, count - 1)):
        gap_ms = max(45.0, rng.gauss(mean_ms, mean_ms * 0.42))
        t += gap_ms / 1000.0
        timestamps.append(t)
    return timestamps


def main() -> int:
    print(
        f"WARNING: {VIRTUAL_DEVICE_NAME} emits synthetic input. Run ONLY on your own machine.",
        file=sys.stderr,
    )
    parser = argparse.ArgumentParser(description="Emit harmless human-like synthetic keystrokes")
    parser.add_argument("--text", default="hello", help="Harmless text to type")
    parser.add_argument("--mean-ms", type=float, default=140.0, help="Mean inter-key gap in ms")
    parser.add_argument("--dry-run", action="store_true", help="Print timestamps without SendInput")
    args = parser.parse_args()

    if args.dry_run:
        for ts in generate_human_timestamps(len(args.text), args.mean_ms):
            print(f"{ts:.6f}")
        return 0

    if os.name != "nt":
        raise RuntimeError("Win32 SendInput demo requires Windows.")

    from virtual_keyboard import send_harmless_text_win32

    rng = random.Random()
    time.sleep(1.5)
    for ch in args.text:
        send_harmless_text_win32(ch, interval_ms=0.0)
        time.sleep(max(0.045, rng.gauss(args.mean_ms, args.mean_ms * 0.42) / 1000.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
