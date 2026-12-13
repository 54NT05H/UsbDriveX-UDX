#!/usr/bin/env python3
"""Demo tool: emits harmless synthetic human-like irregular keystrokes via Linux uinput.

WARNING: This script emits synthetic keyboard input to test keyhunt's detectors.
Only run it on your own machine in a controlled test environment.
"""

from __future__ import annotations

import argparse
import random
import sys
import time

VIRTUAL_DEVICE_NAME = "keyhunt-demo-keyboard"


def generate_human_timestamps(
    count: int,
    mean_ms: float = 140.0,
    seed: int | None = 42,
    start: float = 1000.0,
) -> list[float]:
    """Generate irregular, human-like keystroke timestamps (log-normal-like spread)."""
    rng = random.Random(seed)
    timestamps = [start]
    t = start
    for _ in range(max(0, count - 1)):
        # Human typing varies widely (roughly 55ms to 280ms)
        gap_ms = max(45.0, rng.gauss(mean_ms, mean_ms * 0.42))
        t += gap_ms / 1000.0
        timestamps.append(t)
    return timestamps


def emit_human_string(text: str, mean_ms: float = 140.0) -> None:
    """Create a uinput virtual keyboard and type harmless text with human-like gaps."""
    try:
        from evdev import UInput, ecodes  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("evdev is required on Linux to emit uinput events.") from exc

    char_map = {
        ch: getattr(ecodes, f"KEY_{ch.upper()}")
        for ch in "abcdefghijklmnopqrstuvwxyz0123456789"
        if hasattr(ecodes, f"KEY_{ch.upper()}")
    }
    char_map[" "] = ecodes.KEY_SPACE
    char_map["\n"] = ecodes.KEY_ENTER

    rng = random.Random()
    with UInput(name=VIRTUAL_DEVICE_NAME) as ui:
        time.sleep(0.2)
        for ch in text:
            code = char_map.get(ch.lower())
            if code is None:
                continue
            ui.write(ecodes.EV_KEY, code, 1)
            ui.write(ecodes.EV_SYN, ecodes.SYN_REPORT, 0)
            ui.write(ecodes.EV_KEY, code, 0)
            ui.write(ecodes.EV_SYN, ecodes.SYN_REPORT, 0)
            ui.syn()
            time.sleep(max(0.045, rng.gauss(mean_ms, mean_ms * 0.42) / 1000.0))


def main() -> int:
    print(
        "WARNING: keyhunt-demo-keyboard emits synthetic input. Run ONLY on your own machine.",
        file=sys.stderr,
    )
    parser = argparse.ArgumentParser(description="Emit harmless human-like synthetic keystrokes")
    parser.add_argument("--text", default="hello world test", help="Harmless text to type")
    parser.add_argument("--mean-ms", type=float, default=140.0, help="Mean inter-key gap in ms")
    parser.add_argument("--dry-run", action="store_true", help="Print synthetic timestamps without uinput")
    args = parser.parse_args()

    if args.dry_run:
        for ts in generate_human_timestamps(len(args.text), args.mean_ms):
            print(f"{ts:.6f}")
        return 0

    emit_human_string(args.text, mean_ms=args.mean_ms)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
