#!/usr/bin/env python3
"""Demo tool: emits harmless synthetic fast uniform keystrokes via Linux uinput.

WARNING: This script emits synthetic keyboard input to test keyhunt's detectors.
Only run it on your own machine in a controlled test environment.
"""

from __future__ import annotations

import argparse
import sys
import time

VIRTUAL_DEVICE_NAME = "keyhunt-demo-keyboard"


def generate_uniform_timestamps(count: int, interval_ms: float = 5.0, start: float = 1000.0) -> list[float]:
    """Generate deterministic uniform timestamps for dry-run testing and evaluation."""
    step = interval_ms / 1000.0
    return [start + i * step for i in range(count)]


def emit_uinput_string(text: str, interval_ms: float = 5.0) -> None:
    """Create a uinput virtual keyboard and type harmless text at a uniform interval."""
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

    delay = max(0.0, interval_ms / 1000.0)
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
            time.sleep(delay)


def main() -> int:
    print(
        "WARNING: keyhunt-demo-keyboard emits synthetic input. Run ONLY on your own machine.",
        file=sys.stderr,
    )
    parser = argparse.ArgumentParser(description="Emit harmless uniform synthetic keystrokes")
    parser.add_argument("--text", default="hello world test", help="Harmless text to type")
    parser.add_argument("--interval-ms", type=float, default=5.0, help="Uniform gap in milliseconds")
    parser.add_argument("--dry-run", action="store_true", help="Print synthetic timestamps without uinput")
    args = parser.parse_args()

    if args.dry_run:
        for ts in generate_uniform_timestamps(len(args.text), args.interval_ms):
            print(f"{ts:.6f}")
        return 0

    emit_uinput_string(args.text, interval_ms=args.interval_ms)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
